import json
import time
import httpx
import pytest
from xsiam.client import XSIAMClient
from xsiam.errors import Error
from xsiam.web_tables import request_for
from xsiam.web_session import WebReadClient
from xsiam.xql import XQLEngine
from test_web_session import setup_session


def test_web_nonce_unique_and_rotated_csrf_uses_current_cookie(store):
    setup_session(store)
    sec=store.secret('alpha','web_session')
    sec['read_headers']={'x-xdr-request-token':'old-captured-request','x-csrf-token':'old-csrf'}
    sec['storage_state']['cookies'].append({'name':'csrf_token','value':'current%2Dcsrf','domain':'alpha.example.com','path':'/'})
    store.refresh_secret('alpha','web_session',sec)
    seen=[]
    def respond(r):
        seen.append(r.headers['x-xdr-request-token'])
        assert r.headers['x-csrf-token']=='current-csrf'
        return httpx.Response(200,json={'reply':{'DATA':[{'AGENT_ID':'e1'}]}})
    client=XSIAMClient(store,httpx.MockTransport(respond))
    for _ in range(2):assert client.call('list_endpoints',tenant_id='alpha',backend='web_session',limit=1)['status']=='success'
    assert len(set(seen))==2 and 'old-captured-request' not in seen


def test_web_cookie_refresh_preserves_local_expiry(store):
    setup_session(store)
    with store.db() as db:before=db.execute("SELECT expires FROM secrets WHERE tenant='alpha' AND adapter='web_session'").fetchone()[0]
    web=WebReadClient(store,'alpha');jar=httpx.Cookies();jar.set('session','rotated',domain='alpha.example.com',path='/')
    web.refresh_cookies(store.secret('alpha','web_session'),jar)
    with store.db() as db:after=db.execute("SELECT expires FROM secrets WHERE tenant='alpha' AND adapter='web_session'").fetchone()[0]
    assert before==after
    assert any(c['value']=='rotated' for c in store.secret('alpha','web_session')['storage_state']['cookies'])


@pytest.mark.parametrize('operation,field,value',[('issues','id','issue_1'),('cases','case_id',7),('endpoint','endpoint_id_list','endpoint_1')])
def test_web_fixed_table_and_exact_identity_filter(operation,field,value):
    query,body=request_for(operation,{'request_data':{'search_from':0,'search_to':1,'filters':[{'field':field,'operator':'in','value':[value]}]}})
    assert query['table_name'] in {'ALERTS_VIEW_TABLE','CASE_MANAGER_TABLE','AGENTS_TABLE'}
    assert body['filter_data']['filter']['AND'][0]['SEARCH_VALUE']==value
    assert body['filter_data']['paging']=={'from':0,'to':1}


def test_web_grid_rejects_unreviewed_filter_and_old_range():
    for filters in [[{'field':'arbitrary','operator':'in','value':['x']}],
                    [{'field':'observation_time','operator':'gte','value':1},{'field':'observation_time','operator':'lte','value':10000}]]:
        with pytest.raises(Error):request_for('issues',{'request_data':{'filters':filters}})


def test_web_endpoint_coverage_and_page_warning_both_survive(store):
    setup_session(store)
    client=XSIAMClient(store,httpx.MockTransport(lambda r:httpx.Response(200,json={'reply':{'DATA':[{'AGENT_ID':'e1'}]}})))
    output=client.call('list_endpoints',tenant_id='alpha',backend='web_session',limit=1)
    assert len(output['warnings'])==2
    assert 'other states not searched' in output['warnings'][0]


@pytest.mark.parametrize('address',['203.0.113.10','192.0.2.20'])
def test_endpoint_ip_uses_reviewed_complex_ip_match_not_silent_empty_eq(store,address):
    setup_session(store)
    def respond(r):
        clause=json.loads(r.content)['filter_data']['filter']['AND'][0]
        if clause.get('SEARCH_TYPE')!='ADVANCED_IP_MATCH_EXACT':
            return httpx.Response(200,json={'reply':{'DATA':[]}})
        assert clause['SEARCH_FIELD']=='IP' and clause['SEARCH_VALUE']==address
        return httpx.Response(200,json={'reply':{'DATA':[{'AGENT_ID':'same-endpoint','HOST_NAME':'test-host','IP':['203.0.113.10','192.0.2.20']}]}})
    out=XSIAMClient(store,httpx.MockTransport(respond)).call('list_endpoints',tenant_id='alpha',backend='web_session',ip=address)
    assert out['status']=='success' and out['returned']==1 and out['rows'][0]['endpoint_id']=='same-endpoint'


@pytest.mark.parametrize('invalid',['not-an-ip','203.0.113.0/24','203.0.113.*'])
def test_endpoint_exact_ip_rejects_unreviewed_ranges_before_network(store,invalid):
    setup_session(store)
    out=XSIAMClient(store,httpx.MockTransport(lambda r:pytest.fail('must reject before network'))).call('list_endpoints',tenant_id='alpha',backend='web_session',ip=invalid)
    assert out['error']['code']=='invalid_input'


def test_web_detail_rejects_wrong_entity(store):
    setup_session(store)
    client=XSIAMClient(store,httpx.MockTransport(lambda r:httpx.Response(200,json={'reply':{'DATA':[{'internal_id':'wrong'}]}})))
    out=client.call('get_issue_details',tenant_id='alpha',backend='web_session',issue_id='wanted')
    assert out['error']['code']=='tenant_mismatch'


def test_web_xql_submit_poll_binding_and_no_resubmit(store):
    from xsiam.adapters import WebSessionAdapter
    setup_session(store);calls=[]
    def respond(r):
        body=json.loads(r.content);calls.append(r)
        if r.url.path.endswith('start_investigation'):
            assert body['input_dict']['tenants']==[] and body['input_dict']['schedule'] is None
            assert body['input_dict']['xql'].endswith('| limit 1')
            return httpx.Response(200,json={'reply':'own_query'})
        if r.url.path.endswith('get_single_execution_data'):
            return httpx.Response(200,json={'reply':[{'execution_id':'own_query','PANDA_STATUS':'STATUS_040_OK','row_count':1,'error':None}]})
        assert r.url.params['execution_id']=='own_query' and r.url.params['table_name']=='DDS'
        return httpx.Response(200,json=[{'TABLE_NAME':'XQL','DATA_TYPE':'GRID','TABLE_DATA':{'DATA':[{'sample_ip':'203.0.113.10'}]}}])
    adapter=WebSessionAdapter(store,'alpha',httpx.MockTransport(respond));engine=XQLEngine(store,'alpha',adapter)
    out=engine.search('dataset=sample_events | fields sample_ip',time_range='1h',limit=1,timeout_seconds=5)
    assert out['returned']==1 and len(calls)==3
    assert store.get('queries','alpha','own_query')['adapter']=='web_session'
    assert store.get('queries','alpha','__active__') is None
    with pytest.raises(Error,match='bound'):XQLEngine(store,'beta',adapter).results('own_query')


def test_status_lists_implemented_web_capabilities(store):
    setup_session(store)
    caps=XSIAMClient(store).status('alpha')['web_capabilities']
    assert caps['list_issues']['status']=='reviewed_not_tested'
    assert caps['get_indicator_details']['status']=='reviewed_not_tested'


def test_web_large_completed_query_keeps_id_releases_budget(store):
    setup_session(store)
    store.put('queries','alpha','owned',{'adapter':'web_session','dataset':'sample_events','timeframe':{'from':1,'to':2}})
    store.put('queries','alpha','__active__',{'query_id':'owned'})
    def respond(r):
        if r.url.path.endswith('get_single_execution_data'):
            return httpx.Response(200,json={'reply':[{'execution_id':'owned','PANDA_STATUS':'STATUS_040_OK','row_count':1}]})
        return httpx.Response(200,content=b' '* (512*1024+1),headers={'content-type':'application/json'})
    output=XSIAMClient(store,httpx.MockTransport(respond)).call('get_query_results',tenant_id='alpha',backend='web_session',query_id='owned')
    assert output['error']['code']=='response_too_large' and output['query_id']=='owned'
    assert store.get('queries','alpha','__active__') is None


def test_web_unowned_query_never_reaches_network(store):
    setup_session(store)
    from xsiam.adapters import WebSessionAdapter
    adapter=WebSessionAdapter(store,'alpha',httpx.MockTransport(lambda r:pytest.fail('network must not be called')))
    with pytest.raises(Error):
        adapter.read('xql_results',{'request_data':{'query_id':'foreign','pending_flag':True,'format':'json','limit':1}})


def test_web_dataset_local_pagination(store):
    setup_session(store)
    client=XSIAMClient(store,httpx.MockTransport(lambda r:httpx.Response(200,json={'reply':{'DATA':[{'a':'Raw'},{'b':'Raw'},{'c':'Raw'}]}})))
    out=client.call('list_datasets',tenant_id='alpha',backend='web_session',offset=1,limit=1)
    assert out['rows'][0]['dataset_name']=='b' and out['total']=={'value':3,'relation':'eq'}
    assert out['truncated'] and out['data']['pagination']=='local_offset'


@pytest.mark.parametrize('returned_value,expected_status',[('203.0.113.10','success'),('203.0.113.11','error')])
def test_web_indicator_exact_value_binding(store,returned_value,expected_status):
    setup_session(store)
    def respond(r):
        assert r.url.path=='/api/xti/v1/get_data' and r.url.params['table_name']=='INDICATORS_VIEW_TABLE'
        filters=json.loads(r.content)['filter_data']['filter']['AND']
        assert filters==[{'SEARCH_FIELD':'value','SEARCH_TYPE':'EQ','SEARCH_VALUE':'203.0.113.10'}]
        return httpx.Response(200,json={'reply':{'DATA':[{'value':returned_value,'type':'ip'}]}})
    out=XSIAMClient(store,httpx.MockTransport(respond)).call('get_indicator_details',tenant_id='alpha',backend='web_session',ioc_type='ipv4',value='203.0.113.10')
    assert out['status']==expected_status
    if expected_status=='error':assert out['error']['code']=='tenant_mismatch'


def test_hunt_ignores_reserved_metadata_and_requires_coverage(store):
    from xsiam.hunting import hunt
    store.put('metadata','alpha','__verifier__',{'source':'session verifier','verified_at':'now'})
    with pytest.raises(Error,match='No verified dataset'):
        hunt(None,store,'alpha',[{'type':'sha256','value':'a'*64}])


def test_web_rejects_past_absolute_query_before_submitting(store):
    from xsiam.adapters import WebSessionAdapter
    setup_session(store)
    engine=XQLEngine(store,'alpha',WebSessionAdapter(store,'alpha',httpx.MockTransport(lambda r:pytest.fail('no submit'))))
    with pytest.raises(Error):engine.search('dataset=sample_events',start='2020-01-01T00:00:00Z',end='2020-01-02T00:00:00Z')
    assert store.get('queries','alpha','__active__') is None


def test_web_issue_exclusions_are_combined_with_and(store):
    setup_session(store);captured=[]
    def respond(r):
        captured.extend(json.loads(r.content)['filter_data']['filter']['AND'])
        return httpx.Response(200,json={'reply':{'DATA':[]}})
    out=XSIAMClient(store,httpx.MockTransport(respond)).call('list_issues',tenant_id='alpha',backend='web_session',time_range='30m',
        exclude_categories=['IP'],exclude_detection_methods=['FW','FIREWALL','VULNERABILITY_POLICY'],exclude_statuses=['STATUS_025_RESOLVED'])
    assert out['status']=='success'
    neq=[v for v in captured if v['SEARCH_TYPE']=='NEQ']
    assert len(neq)==5 and {v['SEARCH_FIELD'] for v in neq}=={'alert_category','alert_source','status.progress'}
    assert any(v['SEARCH_TYPE']=='RELATIVE_TIMESTAMP' and v['SEARCH_VALUE']==1800000 for v in captured)


def test_issue_exclusions_never_silently_ignored_by_public_api(api):
    client,calls=api
    out=client.call('list_issues',tenant_id='alpha',backend='public_api',exclude_categories=['IP'])
    assert out['error']['code']=='unsupported_capability' and calls==[]
