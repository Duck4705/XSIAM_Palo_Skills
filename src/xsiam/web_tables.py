"""Read-only grid contracts observed in the authorized console UI.

Only these fixed tables are exposed. No caller can choose a table, URL, or body.
"""
import time
import ipaddress
from .errors import Error

TABLES={
    "issues":("ALERTS_VIEW_TABLE","source_insert_ts","DESC",{"fieldsToExclude":["extended_fields"]},["xdm.resolution_sla","xdm.resolution_timer","xdm.data.information_protection_label"]),
    "cases":("CASE_MANAGER_TABLE","LAST_UPDATE_TIME","DESC",{"fetch_blocked_incidents":False,"CURSOR_TOKEN":None},[]),
    "endpoint":("AGENTS_TABLE","HOST_NAME","ASC",None,["NETWORK_INTERFACE","CLOUD_INFO","SERVERLESS_INFO"]),
    "assets":("UNIFIED_ASSET_MANAGEMENT_AGGREGATED_ASSETS","xdm__asset__name","DESC",{"AGGREGATED_ONLY":True},[]),
    "indicators":("INDICATORS_VIEW_TABLE","modified_on","DESC",None,[]),
}
FIELDS={"issues":{"id":"internal_id","severity":"severity","status.progress":"status.progress","asset_names":"asset_names","detection.method":"alert_source","category":"alert_category"},
        "cases":{"case_id":"CASE_ID","severity":"SEVERITY","status_progress":"STATUS_PROGRESS","asset_names":"UAI_ASSET_NAMES"},
        "endpoint":{"endpoint_id_list":"AGENT_ID","hostname":"HOST_NAME","ip_list":"IP"},
        "assets":{},"indicators":{"indicator":"value"}}


def request_for(operation,body,path_id=None):
    target="assets" if operation=="asset" else operation
    table,sort,order,extra,jsons=TABLES[target]
    data=(body or {}).get("request_data",{})
    if set(data)-{"search_from","search_to","filters"}:raise Error("invalid_input","Unknown grid read parameters")
    first,last=data.get("search_from",0),data.get("search_to",100)
    if not(type(first) is int and type(last) is int and 0<=first<last and last-first<=1000):
        raise Error("invalid_input","Grid range must contain 1..1000 rows")
    clauses=[];window={}
    for item in data.get("filters",[]):
        if set(item)!={"field","operator","value"}:raise Error("invalid_input","Invalid grid filter schema")
        field,op,value=item["field"],item["operator"],item["value"]
        if target=="indicators" and field=="indicator" and op=="EQ" and isinstance(value,str):
            clauses.append({"SEARCH_FIELD":"value","SEARCH_TYPE":"EQ","SEARCH_VALUE":value});continue
        if field in {"observation_time","creation_time"} and op in {"gte","lte"}:
            window[op]=value;continue
        if target=="issues" and field in {"category","detection.method","status.progress"} and op=="not_in" and isinstance(value,list) and len(value)==1 and isinstance(value[0],str):
            clauses.append({"SEARCH_FIELD":FIELDS[target][field],"SEARCH_TYPE":"NEQ","SEARCH_VALUE":value[0]});continue
        if field not in FIELDS[target] or op!="in" or not isinstance(value,list) or len(value)!=1:
            raise Error("unsupported_capability","This Web grid filter has not been reviewed")
        search_type="EQ"
        scalar=value[0]
        if target=="endpoint" and field=="ip_list":
            try:scalar=str(ipaddress.ip_address(scalar))
            except (ValueError,TypeError):raise Error("invalid_input","Endpoint IP filter requires one IPv4 or IPv6 address") from None
            # AGENTS_TABLE IP is a complex IPV4_NG column; EQ silently misses
            # addresses. Its reviewed view definition specifies this exact match.
            search_type="ADVANCED_IP_MATCH_EXACT"
        clauses.append({"SEARCH_FIELD":FIELDS[target][field],"SEARCH_TYPE":search_type,"SEARCH_VALUE":scalar})
    if window:
        if set(window)!={"gte","lte"} or not all(type(v) is int for v in window.values()):
            raise Error("invalid_input","Explicit finite grid time range required")
        duration=window["lte"]-window["gte"]
        if not 0<duration<=31*86400000 or abs(time.time()*1000-window["lte"])>120000:
            raise Error("unsupported_capability","Web grid currently supports relative ranges ending now, at most 31d")
        clauses.append({"SEARCH_FIELD":"source_insert_ts" if target=="issues" else "CREATION_TIME",
                        "SEARCH_TYPE":"RELATIVE_TIMESTAMP","SEARCH_VALUE":duration})
    if operation=="asset":
        from .security import identifier
        clauses.append({"SEARCH_FIELD":"xdm__asset__id","SEARCH_TYPE":"EQ","SEARCH_VALUE":identifier(path_id)})
        first,last=0,1
    if target=="endpoint" and not clauses:
        clauses=[{"OR":[{"SEARCH_FIELD":"AGENT_STATUS","SEARCH_TYPE":"EQ","SEARCH_VALUE":"STATUS_010_CONNECTED"},
                        {"SEARCH_FIELD":"AGENT_STATUS","SEARCH_TYPE":"EQ","SEARCH_VALUE":"STATUS_040_DISCONNECTED"}]}]
    payload={"extraData":extra,"filter_data":{"sort":[{"FIELD":sort,"ORDER":order}],
             "filter":{"AND":clauses},"free_text":"","visible_columns":None,"locked":{},"paging":{"from":first,"to":last}},"jsons":jsons}
    if target=="endpoint":payload["filter_data"]["locked"]=None
    query={"type":"grid","table_name":table}
    if target=="indicators":query.pop("type")
    if target in {"cases","assets"}:query["data_id"]="null"
    if target=="endpoint":query["counts"]="false"
    return query,payload


def normalize(operation,data,body=None):
    try:reply=data["reply"];rows=reply["DATA"]
    except (KeyError,TypeError):raise Error("api_schema_changed","Missing Web grid data") from None
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        raise Error("api_schema_changed","Expected grid row objects")
    mapped=[]
    for raw in rows:
        item=dict(raw)
        if operation=="issues":
            if "internal_id" not in raw:raise Error("api_schema_changed","Issue identity field missing")
            item.update(id=raw["internal_id"],name=raw.get("alert_name"),observation_time=raw.get("source_insert_ts"))
        elif operation=="cases":
            if "CASE_ID" not in raw:raise Error("api_schema_changed","Case identity field missing")
            item.update(case_id=raw["CASE_ID"],case_name=raw.get("NAME"),creation_time=raw.get("CREATION_TIME"),severity=raw.get("SEVERITY"))
        elif operation=="endpoint":
            if "AGENT_ID" not in raw:raise Error("api_schema_changed","Endpoint identity field missing")
            item.update(endpoint_id=raw["AGENT_ID"],endpoint_name=raw.get("HOST_NAME"),last_seen=raw.get("AGENT_LAST_SEEN_TIMESTAMP"))
        elif operation=="indicators":
            expected=(body or {}).get("request_data",{}).get("filters",[])
            if len(expected)!=1 or raw.get("value")!=expected[0].get("value"):
                raise Error("tenant_mismatch","Indicator value differs from the exact requested IOC")
            item.update(indicator=raw["value"])
        else:
            if "xdm__asset__id" not in raw:raise Error("api_schema_changed","Asset identity field missing")
            item.update({"xdm.asset.id":raw["xdm__asset__id"],"xdm.asset.name":raw.get("xdm__asset__name")})
        mapped.append(item)
    # Counts have different meanings across grid versions; leave matching total unknown.
    if operation=="endpoint":
        result={"reply":{"endpoints":mapped}}
        if not (body or {}).get("request_data",{}).get("filters"):
            result["_warnings"]=["Web inventory scope follows console defaults: connected and disconnected endpoints; other states not searched"]
        return result
    if operation=="assets":return {"reply":{"data":mapped,"metadata":{}}}
    if operation=="asset":return {"data":mapped}
    if operation=="indicators":return {"objects":mapped}
    return {"reply":{"DATA":mapped}}
