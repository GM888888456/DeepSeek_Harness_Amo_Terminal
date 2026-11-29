from typing import Any, Optional, Tuple, Set
import re

# ---------- 动作库与内部心理活动泄露检测 ----------

INTERNAL_ACTION_NAMES = {
    "吃瓜追问", "追问细节", "半信半疑", "接软的", "起哄", "跟着骂", "撒娇"
}

_ACTION_LEAK_PATTERNS = [
    # 典型事故用例：半信半疑（真的假的、你确定） / 半信半疑 (真的假的)
    re.compile(r"^(?:半信半疑|吃瓜追问|追问细节|接软的|起哄|跟着骂|撒娇)\s*[（(][^）)]*[）)]\s*$", re.I),
    # 纯动作标签单独作为整句输出，如 "【吃瓜追问】" 或单独一句 "半信半疑"
    re.compile(r"^\s*【?\s*(?:接话动作|吃瓜追问|追问细节|半信半疑|接软的|起哄|跟着骂|撒娇)\s*】?\s*$", re.I),
    # 内部动作表规则泄露：包含【接话动作】或其核心骨架
    re.compile(r"【接话动作】", re.I),
    re.compile(r"·\s*他[^\n\r]+→", re.I),
    re.compile(r"回之前先挑一个动作", re.I),
    re.compile(r"【对话反应指南】", re.I),
]


def is_action_library_leak(text: Any) -> bool:
    """检测是否为内部接话动作库、动作名称或心理活动泄露。
    
    严谨性防误杀：
    - 正常表达「真的假的，你确定？」-> False
    - 正常表达「我有点半信半疑。」-> False
    - 正常表达「吃瓜也挺有意思。」-> False
    - 只有当整句是动作模板、独立动作名或含有内部规则片段时才拦截 -> True
    """
    if not text or not isinstance(text, str):
        return False
    t = text.strip()
    if not t:
        return False

    for pat in _ACTION_LEAK_PATTERNS:
        if pat.search(t):
            return True

    return False

# -*- coding: utf-8 -*-
"""LLM 响应与底层错误统一拦截守卫 (LLM Response Guard).

核心原则：
1. LLM 错误 != LLM 回复。
2. 任何属于 LLM / Provider / Gateway / API 层面的异常与错误，都严禁进入：
   - 人格润色 / 后处理
   - 上下文与对话历史
   - 短期 / 长期记忆
   - 最终发给用户的聊天消息
3. 防误杀机制：
   严禁单凭孤立数字（502、500 等）拦截，必须结合错误结构、HTTP 报错语义与错误关键词。
4. 递归检查与安全限制：
   支持递归遍历 dict / list / object 属性，限制最大深度（默认 3），防止循环引用与大对象序列化崩盘。
"""

import re
import logging
from typing import Any,  Any, Optional, Tuple, Set

logger = logging.getLogger("astrbot")

# ---------- 错误分类体系 ----------

class LLMError(Exception):
    """LLM 统一错误基类"""
    def __init__(self, message: str = "", status_code: Optional[int] = None, error_type: str = "LLMError"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_type = error_type

class GatewayError(LLMError):
    """网关/上游转发错误 (502, 504, Bad Gateway, Gateway Timeout 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 502, error_type="GatewayError")

class ProviderError(LLMError):
    """Provider 内部或服务端异常 (500, 503, InternalServerError, Service Unavailable 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 500, error_type="ProviderError")

class TimeoutError(LLMError):
    """连接或读取超时 (408, 504, Timeout, Connection timed out 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 504, error_type="TimeoutError")

class RateLimitError(LLMError):
    """速率限制/超配额 (429, Rate limit, Too many requests 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 429, error_type="RateLimitError")

class AuthenticationError(LLMError):
    """鉴权/权限错误 (401, 403, Unauthorized, Forbidden, Invalid API key 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 401, error_type="AuthenticationError")

class ModelUnavailableError(LLMError):
    """模型不可用/崩溃 (Model unavailable, All chat models failed 等)"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code or 503, error_type="ModelUnavailableError")

class UnknownLLMError(LLMError):
    """其他未明确归类的 LLM 异常"""
    def __init__(self, message: str = "", status_code: Optional[int] = None):
        super().__init__(message, status_code, error_type="UnknownLLMError")

# ---------- 关键词与特征正则 ----------

DIRECT_ERROR_PHRASES = (
    "all chat models failed",
    "all available chat models are unavailable",
    "internalservererror",
    "internal server error",
    "bad gateway",
    "gateway timeout",
    "gateway time-out",
    "service unavailable",
    "provider unavailable",
    "provider error",
    "llm response error",
    "llm 响应错误",
    "llm error",
    "model unavailable",
    "model failed",
    "upstream error",
    "upstream connect error",
    "connection refused",
    "connection reset",
    "connection timeout",
    "connect timeout",
    "read timeout",
    "too many requests",
    "rate limit reached",
    "exceeded your current quota",
    "insufficient quota",
    "invalid api key",
    "authentication error",
    "unauthorized request",
    "request failed",
    "client has been closed",
    "client is closed",
    "transport closed",
    "runtime client is closed",
    "runtime has been closed",
)

HTTP_STATUS_CODES = {400, 401, 403, 404, 408, 409, 429, 500, 502, 503, 504}

# HTTP 错误码组合特征正则：严禁单数字匹配，必须结合 error / code / status / http 等上下文
# 匹配如: 'Error code: 502', 'status code 503', 'status_code=503', 'HTTP 504', 'code: 429', 'status: 500'
_STATUS_CODE_PATTERN = re.compile(
    r"(?i)\b(?:error[\s_-]*code|status[\s_-]*code|http[\s_-]*status|status|code|err)[\s:=]+(400|401|403|404|408|409|429|500|502|503|504)\b"
)

# 匹配如: '502 Bad Gateway', '503 Service Unavailable', '504 Gateway Time-out', '500 Internal Server Error', '429 Too Many Requests'
_STATUS_WITH_PHRASE_PATTERN = re.compile(
    r"(?i)\b(400\s+bad\s+request|401\s+unauthorized|403\s+forbidden|408\s+request\s+timeout|429\s+too\s+many\s+requests|500\s+internal\s+server\s+error|502\s+bad\s+gateway|503\s+service\s+unavailable|504\s+gateway\s+time-?out)\b"
)

# 异常类名特征（如 APIConnectionError, InternalServerError, RateLimitError 等）
_EXCEPTION_NAME_PATTERN = re.compile(
    r"(?i)\b(?:[a-z0-9_]+)?(?:internalservererror|badgatewayerror|gatewaytimeouterror|ratelimiterror|apierror|connectionerror|timeouterror|authenticationerror|serviceunavailableerror)\b"
)

def classify_error_detail(text_or_obj: Any) -> Tuple[str, Optional[int]]:
    """从文本或对象中解析错误分类与 HTTP 状态码"""
    s = str(text_or_obj or "")
    s_lower = s.lower()
    
    status = None
    m = _STATUS_CODE_PATTERN.search(s)
    if m:
        try:
            status = int(m.group(1))
        except Exception:
            pass
    if not status:
        m2 = _STATUS_WITH_PHRASE_PATTERN.search(s)
        if m2:
            try:
                status = int(m2.group(1).split()[0])
            except Exception:
                pass

    if status in (502, 504) or "bad gateway" in s_lower or "gateway timeout" in s_lower or "upstream" in s_lower:
        return "GatewayError", status or 502
    if status == 429 or "rate limit" in s_lower or "too many requests" in s_lower or "quota" in s_lower:
        return "RateLimitError", status or 429
    if status == 408 or "timeout" in s_lower:
        return "TimeoutError", status or 504
    if status in (401, 403) or "unauthorized" in s_lower or "forbidden" in s_lower or "api key" in s_lower:
        return "AuthenticationError", status or (status or 401)
    if ("all chat models failed" in s_lower or "model unavailable" in s_lower or "models are unavailable" in s_lower
            or "client has been closed" in s_lower or "client is closed" in s_lower
            or "transport closed" in s_lower or "runtime client is closed" in s_lower):
        return "ModelUnavailableError", status or 503
    if status in (500, 503) or "internalservererror" in s_lower or "internal server error" in s_lower or "service unavailable" in s_lower:
        return "ProviderError", status or 500

    return "UnknownLLMError", status

def _match_error_text(text: str) -> bool:
    """检测纯字符串是否为明确的 LLM / Provider 错误文本或内部模板泄露"""
    if is_action_library_leak(text):
        return True
    if not text or not isinstance(text, str):
        return False
    t = text.strip()
    if not t:
        return False
    t_lower = t.lower()

    if _STATUS_CODE_PATTERN.search(t):
        return True

    if _STATUS_WITH_PHRASE_PATTERN.search(t):
        return True

    if _EXCEPTION_NAME_PATTERN.search(t):
        return True

    for phrase in DIRECT_ERROR_PHRASES:
        if phrase in t_lower:
            return True

    return False

def is_llm_error_response(resp: Any, max_depth: int = 3, _visited: Optional[Set[int]] = None) -> bool:
    """判断 resp 是否属于 LLM / Provider / API 异常错误响应。"""
    if resp is None:
        return False

    if _visited is None:
        _visited = set()

    obj_id = id(resp)
    if obj_id in _visited:
        return False
    _visited.add(obj_id)

    if isinstance(resp, Exception):
        return True

    if isinstance(resp, str):
        return _match_error_text(resp)

    if isinstance(resp, (int, float, bool)):
        return False

    if max_depth <= 0:
        return False

    role = getattr(resp, "role", None)
    if role == "err":
        return True

    if isinstance(resp, dict):
        err_val = resp.get("error") or resp.get("err")
        if err_val:
            if isinstance(err_val, (str, dict, list, Exception)):
                if is_llm_error_response(err_val, max_depth - 1, _visited):
                    return True
            else:
                return True

        code_val = resp.get("status") or resp.get("status_code") or resp.get("code")
        if code_val in HTTP_STATUS_CODES:
            for key in ("message", "msg", "detail", "error", "description"):
                if resp.get(key):
                    return True

        for key in ("completion_text", "text", "content", "message", "detail", "result"):
            val = resp.get(key)
            if val and is_llm_error_response(val, max_depth - 1, _visited):
                return True
        return False

    if isinstance(resp, (list, tuple, set)):
        for item in resp:
            if is_llm_error_response(item, max_depth - 1, _visited):
                return True
        return False

    for attr in ("completion_text", "text", "content", "error", "message", "detail", "result"):
        val = getattr(resp, attr, None)
        if val is not None and is_llm_error_response(val, max_depth - 1, _visited):
            return True

    status_code = getattr(resp, "status_code", None) or getattr(resp, "status", None)
    if status_code in HTTP_STATUS_CODES:
        for attr in ("error", "message", "detail", "text"):
            if getattr(resp, attr, None):
                return True

    try:
        attrs = vars(resp)
        if isinstance(attrs, dict):
            for k in ("error", "err", "last_exception", "last_err_response"):
                if k in attrs and is_llm_error_response(attrs[k], max_depth - 1, _visited):
                    return True
    except Exception:
        pass

    return False

def log_llm_blocked(resp: Any, provider: str = "unknown", model: str = "unknown", route: str = "chat"):
    """标准化记录拦截日志（安全脱敏，无 prompt 与用户隐私）"""
    err_type, status = classify_error_detail(resp)
    status_str = str(status) if status is not None else "unknown"
    logger.warning(
        "[amo] LLM response blocked: provider=%s model=%s error=%s status=%s route=%s",
        provider or "unknown",
        model or "unknown",
        err_type,
        status_str,
        route or "chat",
    )
