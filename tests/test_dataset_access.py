import pytest
from xsiam.dataset_access import list_datasets,evidence,record
from xsiam.errors import Error
from xsiam.tool_specs import DatasetList


class Adapter:
    name='public_api'
    def __init__(self,store,tenant='alpha',mode='success',names=None):
        self.store,self.tenant,self.mode=store,tenant,mode
        self.names=names or ['sample_events','unverified_events'];self.calls=[]
    def read(self,op,body=None,**kwargs):
        self.calls.append(op)
        if op=='datasets':return {'reply':[{'dataset_name':name,'type':'Raw'} for name in self.names]}
        if op=='xql_start':
            if self.mode in {'permission_denied','license_restricted','query_timeout'}:raise Error(self.mode)
            return {'reply':'query-'+str(self.calls.count('xql_start'))}
        assert op=='xql_results'
        if self.mode=='pending':return {'reply':{'status':'PENDING'}}
        if self.mode=='failed':return {'reply':{'status':'FAIL'}}
        return {'reply':{'status':'SUCCESS','number_of_results':0,'results':{'data':[]}}}


def test_catalog_is_not_read_authorization_and_does_not_submit(store):
    adapter=Adapter(store)
    out=list_datasets(store,'alpha',adapter)
    assert adapter.calls==['datasets']
    assert all(r['read_access']['status']=='unknown' and r['read_access']['can_read'] is None for r in out['rows'])


def test_empty_query_success_confirms_read_access(store):
    adapter=Adapter(store)
    out=list_datasets(store,'alpha',adapter,check_access=True,dataset_names=['sample_events'])
    access=out['rows'][0]['read_access']
    assert access['status']=='readable' and access['can_read'] is True and access['query_id']=='query-1'
    assert out['data']['access_checks_submitted']==1
    assert store.get('queries','alpha','__active__') is None
    assert 'session_binding' not in str(out)


@pytest.mark.parametrize('code',['permission_denied','license_restricted'])
def test_only_explicit_denials_set_can_read_false(store,code):
    out=list_datasets(store,'alpha',Adapter(store,mode=code),check_access=True,dataset_names=['sample_events'])
    access=out['rows'][0]['read_access']
    assert access['status']==code and access['can_read'] is False
    assert store.get('queries','alpha','__active__') is None


@pytest.mark.parametrize('mode,reason',[('query_timeout','query_timeout'),('failed','invalid_xql')])
def test_query_errors_do_not_become_locked(store,mode,reason):
    out=list_datasets(store,'alpha',Adapter(store,mode=mode),check_access=True,dataset_names=['sample_events'])
    access=out['rows'][0]['read_access']
    assert access['status']=='unknown' and access['can_read'] is None and access['reason']==reason


def test_no_guessed_fields_or_queries_when_schema_missing(store):
    adapter=Adapter(store)
    out=list_datasets(store,'alpha',adapter,check_access=True,dataset_names=['unverified_events'])
    assert adapter.calls==['datasets']
    assert out['rows'][0]['read_access']['reason']=='verified_schema_unavailable'


def test_history_isolated_by_tenant_adapter_and_new_login(store):
    record(store,'alpha','public_api','sample_events','readable','q1')
    assert evidence(store,'alpha','public_api','sample_events')['can_read'] is True
    assert evidence(store,'beta','public_api','sample_events')['status']=='unknown'
    assert evidence(store,'alpha','web_session','sample_events')['status']=='unknown'
    old=store.secret('alpha','public_api');old['verified_at']='2026-12-01T01:00:00Z'
    store.save_secret('alpha','public_api',old)
    assert evidence(store,'alpha','public_api','sample_events')['status']=='unknown'


def test_expired_access_history_is_unknown(store):
    record(store,'alpha','public_api','sample_events','permission_denied')
    cap=store.get('capabilities','alpha','dataset_access:public_api:sample_events');cap['expires']=0
    store.put('capabilities','alpha','dataset_access:public_api:sample_events',cap)
    assert evidence(store,'alpha','public_api','sample_events')['status']=='unknown'


def test_pending_probe_keeps_query_id_and_prevents_new_submit(store,monkeypatch):
    import xsiam.xql as xql
    original=xql.XQLEngine.search
    def quick(self,query,**kwargs):return original(self,query,**{**kwargs,'timeout_seconds':1})
    monkeypatch.setattr(xql.XQLEngine,'search',quick)
    schema=store.get('metadata','alpha','sample_events');store.put('metadata','alpha','second_events',schema)
    adapter=Adapter(store,mode='pending',names=['sample_events','second_events'])
    out=list_datasets(store,'alpha',adapter,check_access=True)
    assert out['is_partial'] and out['rows'][0]['read_access']['status']=='query_pending'
    assert adapter.calls.count('xql_start')==1
    assert out['data']['pending_access_checks'][0]['query_id']=='query-1'
    assert store.get('queries','alpha','__active__')['query_id']=='query-1'


def test_probe_budget_and_pagination(store):
    schema=store.get('metadata','alpha','sample_events')
    for n in ['second_events','third_events']:store.put('metadata','alpha',n,schema)
    adapter=Adapter(store,names=['sample_events','second_events','third_events'])
    out=list_datasets(store,'alpha',adapter,check_access=True,access_check_limit=1,offset=1,limit=2)
    assert out['rows'][0]['dataset_name']=='second_events'
    assert out['rows'][0]['read_access']['can_read'] is True
    assert out['rows'][1]['read_access']['reason']=='access_check_budget_exhausted'
    assert adapter.calls.count('xql_start')==1


def test_requested_dataset_must_be_in_current_catalog(store):
    adapter=Adapter(store)
    with pytest.raises(Error):list_datasets(store,'alpha',adapter,dataset_names=['foreign_events'],check_access=True)
    assert adapter.calls==['datasets']


def test_schema_bounds_and_boolean_default():
    assert DatasetList(tenant_id='alpha').check_access is False
    for data in [{'access_check_limit':6},{'dataset_names':['x | call evil']},{'access_timeout_seconds':61}]:
        with pytest.raises(ValueError):DatasetList(tenant_id='alpha',**data)
