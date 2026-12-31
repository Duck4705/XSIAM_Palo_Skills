"""Fixed query-job contracts observed in the authorized XQL console.

Result metadata and rows share the normal 512 KiB response ceiling. Broad
projections may exceed it; the caller must request fewer verified fields.
"""
import time
from uuid import uuid4
from .errors import Error
from .xql import validate_query, validate_epoch_range


def request_for(operation,body,store,tenant):
    data=(body or {}).get("request_data",{})
    if operation=="xql_history":
        if set(data)!={"query"} or not isinstance(data["query"],str):
            raise Error("invalid_input","Exact query syntax is required for history reconciliation")
        validate_query(data["query"],store,tenant)
        # Read endpoint and equality-filter envelope observed in the local UI review.
        # Restrict this internal recovery read to exact syntax, never all-user history.
        return None,{"filter_data":{"filter":{"OR":[{"SEARCH_FIELD":"QUERY_SYNTAX","SEARCH_TYPE":"EQ","SEARCH_VALUE":data["query"]}]}}}
    if operation=="xql_start":
        if set(data)!={"query","tenants","timeframe"} or data["tenants"]!=[]:
            raise Error("invalid_input","One tenant and explicit query timeframe required")
        validate_query(data["query"],store,tenant)
        window=data["timeframe"];validate_epoch_range(window)
        if abs(time.time()*1000-window["to"])>120000:
            raise Error("unsupported_capability","Reviewed Web XQL supports relative time ranges ending now")
        return None,{"input_dict":{"query_definition_name":"XQL-"+uuid4().hex[:12],
            "xql":data["query"],"run_in_background":False,"schedule":None,
            "notification_link":"xql/xql-search/_EXECUTION_ID_","tenants":[],"query_editor":"xql"},
            "timeframe":{"relativeTime":window["to"]-window["from"]},"ttl":"0",
            "query_source_metadata":{"source":"investigation"}}
    if set(data)!={"query_id","pending_flag","limit","format"} or data["pending_flag"] is not True or data["format"]!="json" or type(data["limit"]) is not int or not 1<=data["limit"]<=1000:
        raise Error("invalid_input","Invalid bounded query result request")
    info=store.get("queries",tenant,data["query_id"])
    if not info or info.get("adapter")!="web_session":
        raise Error("tenant_mismatch","Query is not bound to this tenant Web adapter")
    if operation=="xql_status":
        return None,{"request_data":{"execution_id":data["query_id"]}}
    return {"table_name":"DDS","execution_id":data["query_id"],"get_data":"true"},{}


def normalize(operation,data,body):
    if operation=="xql_history":
        try:rows=data["reply"]["DATA"]
        except (KeyError,TypeError):raise Error("api_schema_changed","Missing query history rows") from None
        if not isinstance(rows,list):raise Error("api_schema_changed","Invalid query history rows")
        from .security import identifier
        for row in rows:
            if (not isinstance(row,dict) or type(row.get("EXECUTION_TIMESTAMP")) is not int
                    or not isinstance(row.get("STATUS"),str) or not isinstance(row.get("EXECUTION_ID"),str)):
                raise Error("api_schema_changed","Invalid query history identity or state")
            identifier(row.get("EXECUTION_ID"))
            if row.get("QUERY_SYNTAX")!=body["request_data"]["query"]:
                raise Error("tenant_mismatch","Query history did not honor the exact syntax filter")
        return {"reply":rows}
    if operation=="xql_start":
        from .security import identifier
        return {"reply":identifier(data["reply"])}
    if operation=="xql_status":
        rows=data["reply"]
        if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):
            raise Error("api_schema_changed","Expected one query execution status")
        row=rows[0]
        if row.get("execution_id")!=body["request_data"]["query_id"]:
            raise Error("tenant_mismatch","Query execution identity mismatch")
        state=row.get("PANDA_STATUS")
        if not isinstance(state,str):raise Error("api_schema_changed","Missing query state")
        status="FAIL" if row.get("error") or "FAIL" in state else "SUCCESS" if state=="STATUS_040_OK" else "PENDING"
        count=row.get("row_count")
        if count is not None and (type(count) is not int or count<0):raise Error("api_schema_changed","Invalid query row count")
        return {"reply":{"status":status,"number_of_results":count}}
    if not isinstance(data,list) or len(data)!=1 or not isinstance(data[0],dict):
        raise Error("api_schema_changed","Expected one query result view")
    table=data[0]
    if table.get("TABLE_NAME")!="XQL" or table.get("DATA_TYPE")!="GRID":
        raise Error("api_schema_changed","Query result view type changed")
    rows=table["TABLE_DATA"]["DATA"]
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        raise Error("api_schema_changed","Expected query event objects")
    limit=body["request_data"]["limit"]
    return {"reply":{"status":"SUCCESS","results":{"data":rows[:limit]},"number_of_results":len(rows)}}
