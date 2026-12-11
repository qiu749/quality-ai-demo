"""真实 MOM 只读适配器。失败时返回未接入/错误，绝不偷偷切到 mock。

不把 token、密码写入日志或文件。过站/配粉/SPC 只读查询，失败如实返回未接入。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.core.providers.http_cache import (
    get_http_cache,
    get_token_cache,
    make_cache_key,
)

# 测试可 monkeypatch 此工厂，避免真实出网。
def build_http_client(**kwargs) -> httpx.Client:
    return httpx.Client(**kwargs)
from app.core.providers.base import ProviderResult
from app.core.providers.normalize import (
    normalize_pull_record,
    normalize_standard,
    normalize_wo_no,
    powder_feature_dict,
)

logger = logging.getLogger(__name__)
_LOGIN_LOCK = threading.Lock()


class MOMNotConnectedError(RuntimeError):
    pass


def _extract_records(payload: Any) -> tuple[list[dict[str, Any]], int]:
    if payload is None:
        return [], 0
    data = payload.get("data", payload) if isinstance(payload, dict) else payload
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)], len(data)
    if not isinstance(data, dict):
        return [], 0
    for key in ("records", "list", "rows", "items", "content"):
        if isinstance(data.get(key), list):
            rows = [x for x in data[key] if isinstance(x, dict)]
            total = data.get("total") or data.get("totalCount") or len(rows)
            return rows, int(total)
    return [], int(data.get("total") or 0)


class MOMApiProvider:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.source = "real"
        self.source_label = "真实 MOM（只读）"
        self._token: str | None = None
        self._last_http_meta: dict[str, Any] = {
            "cached": False,
            "cache_ttl_sec": self.settings.cache_ttl_sec,
            "cached_at": None,
        }

    def _token_cache_key(self) -> str:
        return f"{self.settings.mom_login_account}@{self.settings.mom_portal}"

    def _ttl_for_url(self, url: str) -> int:
        if "push-pull-force-standard-config" in url:
            return int(self.settings.standards_cache_ttl_sec)
        return int(self.settings.cache_ttl_sec)

    def _fresh_meta(self, ttl: int) -> dict[str, Any]:
        return {"cached": False, "cache_ttl_sec": ttl, "cached_at": None}

    def _auth_headers(self, token: str | None = None) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "renterid": self.settings.mom_renter_id,
            "siteid": self.settings.mom_site_id,
            "time-zone": "Asia/Shanghai",
            "Origin": self.settings.mom_portal,
        }
        if token:
            headers["Authorization"] = token  # 裸 token，不要 Bearer
        return headers

    def _login(self, force: bool = False) -> str:
        if not self.settings.mom_login_account or not self.settings.mom_login_password:
            raise MOMNotConnectedError("未配置 MOM_LOGIN_ACCOUNT / MOM_LOGIN_PASSWORD，真实接口未接入")
        cache_key = self._token_cache_key()
        tokens = get_token_cache()
        if not force:
            cached = tokens.get(cache_key)
            if cached:
                self._token = cached
                return cached
        # 单飞锁：并发请求遇到 token 过期时只发一次登录请求，防止门户限流
        with _LOGIN_LOCK:
            if not force:
                cached = tokens.get(cache_key)
                if cached:
                    self._token = cached
                    return cached
            url = f"{self.settings.mom_portal.rstrip('/')}/imes/msmService/open-all/v1/auth/login"
            try:
                with build_http_client(timeout=self.settings.mom_timeout_sec) as client:
                    resp = client.post(
                        url,
                        headers={"Content-Type": "application/json", "Authorization-Type": "1"},
                        json={
                            "loginPwd": self.settings.mom_login_password,
                            "loginAccount": self.settings.mom_login_account,
                            "tenantId": self.settings.mom_tenant_id,
                            "siteid": self.settings.mom_site_id,
                        },
                    )
                    resp.raise_for_status()
                    body = resp.json()
            except Exception as exc:  # noqa: BLE001
                logger.warning("MOM 登录失败: %s", exc.__class__.__name__)
                tokens.invalidate(cache_key)
                raise MOMNotConnectedError(f"真实 MOM 登录失败: {exc.__class__.__name__}") from exc
            data = body.get("data") if isinstance(body, dict) else None
            token = None
            if isinstance(data, dict):
                token = data.get("token")
            elif isinstance(data, str):
                token = data
            if not token and isinstance(body, dict):
                token = body.get("token")
            if not token:
                raise MOMNotConnectedError("真实 MOM 登录成功但未返回 token")
            token = str(token).replace("\n", "").replace("\r", "").strip()
            self._token = token
            tokens.set(cache_key, token, self.settings.token_ttl_sec)
            return token

    def _request(self, method: str, path: str, *, json_body: dict | None = None, params: dict | None = None) -> Any:
        url = path if path.startswith("http") else f"{self.settings.mom_api_base.rstrip('/')}{path}"
        ttl = self._ttl_for_url(url)
        cache = get_http_cache()
        key = make_cache_key(method, url, body=json_body, params=params)
        hit = cache.get(key)
        if hit is not None:
            self._last_http_meta = hit.as_meta(cached=True)
            return hit.value
        self._last_http_meta = self._fresh_meta(ttl)
        token = self._token or self._login()
        try:
            with build_http_client(timeout=self.settings.mom_timeout_sec) as client:
                resp = client.request(
                    method,
                    url,
                    headers=self._auth_headers(token),
                    json=json_body,
                    params=params,
                )
                if resp.status_code in (401, 403):
                    token = self._login(force=True)
                    resp = client.request(
                        method,
                        url,
                        headers=self._auth_headers(token),
                        json=json_body,
                        params=params,
                    )
                resp.raise_for_status()
                payload = resp.json()
        except MOMNotConnectedError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("MOM 请求失败 %s %s: %s", method, path, exc.__class__.__name__)
            raise MOMNotConnectedError(f"真实 MOM 请求失败: {exc.__class__.__name__}") from exc
        entry = cache.set(key, payload, ttl)
        self._last_http_meta = entry.as_meta(cached=False)
        return payload

    def health(self) -> dict[str, Any]:
        try:
            self._login()
            token_cached = get_token_cache().has_valid(self._token_cache_key())
            return {
                "connected": True,
                "source": self.source,
                "source_label": self.source_label,
                "message": "真实 MOM 登录成功（只读）",
                "cache_ttl_sec": self.settings.cache_ttl_sec,
                "token_cached": token_cached,
            }
        except MOMNotConnectedError as exc:
            return {
                "connected": False,
                "source": self.source,
                "source_label": self.source_label,
                "message": str(exc),
                "cache_ttl_sec": self.settings.cache_ttl_sec,
                "token_cached": False,
            }

    def list_standards(self) -> ProviderResult:
        try:
            payload = self._request("POST", "/v1/push-pull-force-standard-config/page", json_body={"current": 1, "size": 200})
            rows, total = _extract_records(payload)
            records = [normalize_standard(r) for r in rows]
            return ProviderResult(
                records=records,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=total or len(records),
                message="真实标准配置已读取",
                extras=dict(self._last_http_meta),
            )
        except MOMNotConnectedError as exc:
            return ProviderResult(
                records=[],
                source=self.source,
                source_label=self.source_label,
                connected=False,
                message=str(exc),
                gaps=["真实标准配置接口不可用"],
            )

    def _standards(self) -> list[dict[str, Any]]:
        # 标准配置走更长 TTL 的 HTTP 缓存，避免进程内无过期的二次缓存。
        result = self.list_standards()
        return result.records if result.connected else []

    def get_powder_features(self, wo_no: str | None) -> dict[str, Any] | None:
        detail = self.get_powder_details(wo_no)
        return detail.get("features")

    def get_powder_details(self, wo_no: str | None) -> dict[str, Any]:
        key = normalize_wo_no(wo_no)
        if not key or not self.settings.powder_enabled:
            feats = powder_feature_dict([], key)
            return {
                "matched": False,
                "wo_no": wo_no,
                "order_no": key,
                "items": [],
                "features": feats,
                "message": "工单号为空或配粉查询未启用",
            }
        try:
            details = self._fetch_powder_details(key)
            feats = powder_feature_dict(details, key)
            matched = bool(details)
            if matched:
                message = f"已对齐配粉 OrderNo={key}（工单去后缀 -01）"
            else:
                message = f"工单 {wo_no}（对齐键 {key}）没有配粉记录"
            items = [
                {
                    "material_name": d.get("material_name"),
                    "target_weight": d.get("target_weight"),
                    "actual_weight": d.get("actual_weight"),
                }
                for d in details
            ]
            return {
                "matched": matched,
                "wo_no": wo_no,
                "order_no": key,
                "items": items,
                "features": feats,
                "message": message,
            }
        except Exception as exc:  # noqa: BLE001
            logger.info("配粉看板未取到工单 %s: %s", key, exc.__class__.__name__)
            feats = powder_feature_dict([], key)
            feats["powder_error"] = exc.__class__.__name__
            return {
                "matched": False,
                "wo_no": wo_no,
                "order_no": key,
                "items": [],
                "features": feats,
                "message": f"配粉看板请求失败: {exc.__class__.__name__}",
                "connected": False,
            }

    def _fetch_powder_details(self, order_no: str) -> list[dict[str, Any]]:
        # 配粉看板无需登录。日期格式要求 yyyy-MM-dd HH:mm:ss，本方法只按工单号查询。
        def call(method: str, data: dict[str, Any]) -> Any:
            import json as json_lib

            url = self.settings.powder_base
            params = {"Class": "KanBanApi", "Method": method, "Data": json_lib.dumps(data, ensure_ascii=False)}
            ttl = int(self.settings.cache_ttl_sec)
            cache = get_http_cache()
            key = make_cache_key("GET", url, params=params)
            hit = cache.get(key)
            if hit is not None:
                return hit.value
            with build_http_client(timeout=self.settings.mom_timeout_sec) as client:
                resp = client.get(url, params=params)
                resp.raise_for_status()
                try:
                    payload = resp.json()
                except Exception:
                    payload = resp.text
            cache.set(key, payload, ttl)
            return payload

        # 1. 先按工单号查真实配粉称重明细（GetOrderOperForOrderNoNum）
        actual_by_mat: dict[str, float] = {}
        payload_num = call(
            "GetOrderOperForOrderNoNum",
            {"StartTime": "2020-01-01 00:00:00", "EndTime": "2099-12-31 23:59:59", "OrderNo": order_no},
        )
        num_rows = payload_num.get("Data") if isinstance(payload_num, dict) else payload_num
        if isinstance(num_rows, list):
            for r in num_rows:
                if not isinstance(r, dict):
                    continue
                mat = str(r.get("MaterialNo") or r.get("MaterialName") or "").strip()
                val = r.get("ActuralNum")
                if mat and val is not None:
                    try:
                        actual_by_mat[mat] = actual_by_mat.get(mat, 0.0) + float(val)
                    except (TypeError, ValueError):
                        pass

        # 2. 再通过 GetOrderNo 查 OrderID（GUID）-> GetOrderNoDetail 拿 BOM 预估量与配方基准值
        details: list[dict[str, Any]] = []
        ord_res = call(
            "GetOrderNo",
            {
                "StartTime": "2020-01-01 00:00:00",
                "EndTime": "2099-12-31 23:59:59",
                "OrderNo": order_no,
                "ProductType": "",
                "MaterialNo": "",
                "pageIndex": 1,
                "pageSize": 5,
            },
        )
        order_id = None
        if isinstance(ord_res, dict) and isinstance(ord_res.get("Data"), dict):
            oset = ord_res["Data"].get("orderSet") or []
            for item in oset:
                if isinstance(item, dict) and str(item.get("OrderNo") or "").strip() == order_no:
                    order_id = item.get("OrderID")
                    break
            if not order_id and oset and isinstance(oset[0], dict):
                order_id = oset[0].get("OrderID")

        seen_mats: set[str] = set()
        if order_id:
            det_res = call("GetOrderNoDetail", {"OrderID": order_id, "OrderNo": order_no})
            det_data = det_res.get("Data") if isinstance(det_res, dict) else None
            if isinstance(det_data, dict):
                # 优先取历史配方中的 orderDetails（含 BaseNum / MaterialDef / Accuracy）
                order_list = det_data.get("orderList") or []
                bom_map: dict[str, float] = {}
                for b in det_data.get("prdTaskDetails") or []:
                    if not isinstance(b, dict):
                        continue
                    mc = str(b.get("MaterialCode") or b.get("MaterialName") or "").strip()
                    if mc and b.get("StdQty") is not None:
                        try:
                            bom_map[mc] = float(b["StdQty"])
                        except (TypeError, ValueError):
                            pass
                if order_list and isinstance(order_list[0], dict):
                    for od in order_list[0].get("orderDetails") or []:
                        if not isinstance(od, dict):
                            continue
                        mat = str(od.get("MaterialNo") or od.get("MaterialName") or "").strip()
                        if not mat:
                            continue
                        seen_mats.add(mat)
                        details.append(
                            {
                                "material_name": mat,
                                "material_def": od.get("MaterialDef") or od.get("MaterialTypeName"),
                                "target_weight": od.get("BaseNum") if od.get("BaseNum") is not None else bom_map.get(mat),
                                "actual_weight": actual_by_mat.get(mat),
                                "accuracy": od.get("Accuracy"),
                                "order_no": order_no,
                            }
                        )
                elif bom_map:
                    for mat, std_q in bom_map.items():
                        if mat in actual_by_mat:
                            seen_mats.add(mat)
                            details.append(
                                {
                                    "material_name": mat,
                                    "target_weight": std_q,
                                    "actual_weight": actual_by_mat.get(mat),
                                    "order_no": order_no,
                                }
                            )

        # 3. 补齐仅出现在实称用量里的物料
        for mat, act in actual_by_mat.items():
            if mat not in seen_mats:
                details.append(
                    {
                        "material_name": mat,
                        "target_weight": None,
                        "actual_weight": act,
                        "order_no": order_no,
                    }
                )
        return details

    def list_pull_force(
        self,
        *,
        process_type: int | None = None,
        wo_no: str | None = None,
        barcode: str | None = None,
        test_type: int | None = None,
        current: int = 1,
        size: int = 50,
        start_time: str | None = None,
        end_time: str | None = None,
    ) -> ProviderResult:
        body: dict[str, Any] = {"current": current, "size": size}
        # 请求体 type：1=WB 焊线，2=PB 固晶。行内 type 常为 null。
        if process_type in (1, 2):
            body["type"] = process_type
        if wo_no:
            body["woNo"] = wo_no
        if barcode:
            body["barcode"] = barcode
        try:
            payload = self._request("POST", "/pull-push-force/page", json_body=body)
            list_meta = dict(self._last_http_meta)
            rows, total = _extract_records(payload)
            standards = self._standards()
            records = []
            for raw in rows:
                rec = normalize_pull_record(raw, standards)
                if test_type is not None and rec.get("test_type") != test_type:
                    continue
                rec.update(self.get_powder_features(rec.get("wo_no")) or {})
                records.append(rec)
            return ProviderResult(
                records=records,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=total or len(records),
                message="真实白光拉力/推力数据（只读）",
                gaps=[
                    "现场未做数采，没有焊线/固晶机台设定参数（超声、键合力、时间、线弧、程序号），本周不作为特征",
                    "不是每个工单都有配粉记录",
                ],
                extras=list_meta,
            )
        except MOMNotConnectedError as exc:
            return ProviderResult(
                records=[],
                source=self.source,
                source_label=self.source_label,
                connected=False,
                message=str(exc),
                gaps=["真实拉力接口未接入或当前网络不可达"],
            )

    def iter_pull_force(self) -> list[dict[str, Any]]:
        # 只读分页拉取，供训练脚本在明确授权的真实只读模式下使用。默认演示走 mock。
        all_rows: list[dict[str, Any]] = []
        for process_type in (1, 2):
            current = 1
            while current <= 20:
                page = self.list_pull_force(process_type=process_type, current=current, size=100)
                if not page.connected:
                    raise MOMNotConnectedError(page.message)
                all_rows.extend(page.records)
                if len(page.records) < 100 or len(all_rows) >= (page.total or 0) and process_type == 2:
                    break
                if not page.records:
                    break
                current += 1
        return all_rows

    def get_pull_force(self, record_id: str | int) -> dict[str, Any] | None:
        # 真实列表接口以分页为主；先在最近页中查找，找不到则返回空并保留真实来源语义。
        for process_type in (1, 2, None):
            page = self.list_pull_force(process_type=process_type, current=1, size=100)
            if not page.connected:
                return None
            for rec in page.records:
                if str(rec.get("id")) == str(record_id):
                    return rec
        return None

    def get_process_tracking(self, barcode: str) -> ProviderResult:
        try:
            payload = self._request(
                "POST",
                "/wholeProcessTracking/getWholeProcessTracking",
                json_body={"barcode": barcode},
            )
            rows, total = _extract_records(payload)
            if not rows and isinstance(payload, dict):
                data = payload.get("data")
                if isinstance(data, dict):
                    for key in ("steps", "processList", "trackingList", "records", "list"):
                        if isinstance(data.get(key), list):
                            rows = [x for x in data[key] if isinstance(x, dict)]
                            break
                    if not rows and data:
                        # 有的接口直接返回工单头 + 步骤字段
                        maybe = data.get("processTracking") or data.get("wholeProcessTracking")
                        if isinstance(maybe, list):
                            rows = [x for x in maybe if isinstance(x, dict)]
            steps = [_normalize_real_step(r, barcode) for r in rows]
            missing = [code for code in ("PB", "WB", "PC") if not any(s.get("step_code") == code for s in steps)]
            gaps = ["现场未做数采，没有焊线/固晶机台设定参数（超声、键合力、时间、线弧、程序号），本周不查询 MDM/EDC、不编造、不作为特征"]
            if missing:
                gaps.append("响应中未见步骤: " + "、".join(missing))
            return ProviderResult(
                records=steps,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=total or len(steps),
                message="真实全流程过站（只读）" if steps else f"条码 {barcode} 过站结果为空",
                gaps=gaps,
                extras={"barcode": barcode, "missing_steps": missing, "raw_keys": list(rows[0].keys()) if rows else []},
            )
        except MOMNotConnectedError as exc:
            return ProviderResult(
                records=[],
                source=self.source,
                source_label=self.source_label,
                connected=False,
                message=str(exc),
                gaps=["全流程过站接口未接入或当前网络不可达"],
                extras={"barcode": barcode},
            )

    def list_spc(
        self,
        *,
        barcode: str | None = None,
        wo_no: str | None = None,
        test_type: int | None = None,
    ) -> ProviderResult:
        body: dict[str, Any] = {"current": 1, "size": 50}
        if barcode:
            body["barcode"] = barcode
        if wo_no:
            body["woNo"] = wo_no
        try:
            payload = self._request("POST", "/pull-push-force-spc-info/page", json_body=body)
            rows, total = _extract_records(payload)
            records = [_normalize_real_spc(r) for r in rows]
            if test_type is not None:
                records = [r for r in records if r.get("test_type") == test_type]
            return ProviderResult(
                records=records,
                source=self.source,
                source_label=self.source_label,
                connected=True,
                total=total or len(records),
                message="SPC 单值仅作对照与规则核查，不是机台设定参数，也不是色温标签",
                gaps=["SPC 单值不可当作焊线机设定参数"],
            )
        except MOMNotConnectedError as exc:
            return ProviderResult(
                records=[],
                source=self.source,
                source_label=self.source_label,
                connected=False,
                message=str(exc),
                gaps=["SPC 接口未接入或当前网络不可达"],
            )


def _guess_step_code(row: dict[str, Any]) -> str | None:
    for key in ("stepCode", "step_code", "processCode", "process_code", "opCode", "stationCode"):
        val = row.get(key)
        if val in {"PB", "WB", "PC"}:
            return val
        if isinstance(val, str) and val.upper() in {"PB", "WB", "PC"}:
            return val.upper()
    blob = " ".join(str(v) for v in row.values() if isinstance(v, str))
    if "固晶" in blob or "PB" in blob.split():
        return "PB"
    if "焊线" in blob or "WB" in blob.split():
        return "WB"
    if "点胶" in blob or "PC" in blob.split():
        return "PC"
    return None


def _normalize_real_step(row: dict[str, Any], barcode: str) -> dict[str, Any]:
    from app.constants import STEP_LABEL
    from app.core.providers.normalize import first_present

    code = _guess_step_code(row)
    params = {}
    for key in ("params", "param", "parameters", "extJson", "extInfo", "info"):
        raw = row.get(key)
        if isinstance(raw, dict):
            params = raw
            break
        if isinstance(raw, str) and raw.startswith("{"):
            import json
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    params = parsed
                    break
            except Exception:
                pass
    # 明确不抽取/不编造焊线机设定参数字段
    forbidden = {"ultrasonic", "超声", "bondForce", "键合力", "bondTime", "焊接时间", "loop", "线弧", "programNo", "程序号"}
    cleaned = {k: v for k, v in (params or {}).items() if k not in forbidden and not any(f.lower() in str(k).lower() for f in ("ultrasonic", "bondForce", "bondTime", "programNo"))}
    return {
        "id": first_present(row, "id"),
        "barcode": first_present(row, "barcode") or barcode,
        "wo_no": first_present(row, "woNo", "wo_no"),
        "step_code": code,
        "step_name": first_present(row, "stepName", "step_name", "processName") or STEP_LABEL.get(code or "", code),
        "step_seq": first_present(row, "stepSeq", "seq", "sortNo"),
        "machine_name": first_present(row, "machineName", "machine_name", "eqpName"),
        "line_name": first_present(row, "lineName", "line_name"),
        "start_time": first_present(row, "startTime", "start_time", "inTime"),
        "end_time": first_present(row, "endTime", "end_time", "outTime"),
        "result": first_present(row, "result", "status"),
        "material_code": first_present(row, "materialCode", "material_code", "itemCode"),
        "material_name": first_present(row, "materialName", "material_name", "itemName"),
        "material_lot": first_present(row, "materialLot", "lotNo", "batchNo"),
        "params": cleaned,
        "remark": first_present(row, "remark", "memo"),
        "raw": row,
    }


def _normalize_real_spc(row: dict[str, Any]) -> dict[str, Any]:
    from app.core.providers.normalize import first_present, to_float

    test_type = first_present(row, "testType", "test_type")
    try:
        test_type = int(test_type) if test_type is not None else None
    except (TypeError, ValueError):
        test_type = None
    return {
        "id": first_present(row, "id"),
        "barcode": first_present(row, "barcode"),
        "wo_no": first_present(row, "woNo", "wo_no"),
        "part_model": first_present(row, "partModel", "part_model"),
        "test_type": test_type,
        "check_item": first_present(row, "checkItem", "check_item"),
        "check_time": first_present(row, "checkTime", "check_time"),
        "spc_value": to_float(first_present(row, "spcValue", "spc_value", "value", "singleValue", "force")),
        "cl": to_float(first_present(row, "cl", "centerLine")),
        "lcl": to_float(first_present(row, "lcl", "LCL", "lowerLimit")),
        "ucl": to_float(first_present(row, "ucl", "UCL", "upperLimit")),
        "result": first_present(row, "result"),
        "machine_name": first_present(row, "machineName", "machine_name"),
        "role": "对照单值，非正式设定参数",
    }
