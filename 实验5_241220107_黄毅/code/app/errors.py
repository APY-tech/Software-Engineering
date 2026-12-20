"""业务错误：带 HTTP 状态码、错误码与可读消息。"""

from __future__ import annotations


class ApiError(Exception):
    """由服务层或接口层抛出，由 HTTP 入口统一转换为 JSON 错误响应。"""

    def __init__(self, status: int, code: str, message: str,
                 headers: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.headers = headers or {}


def bad_request(message: str) -> ApiError:
    """缺字段、未知字段或取值不合规（422）。"""
    return ApiError(422, "INVALID_REQUEST", message)


def unauthorized(message: str = "需要有效的访问令牌") -> ApiError:
    """受保护接口的令牌缺失或无效（401，Bearer 挑战）。"""
    return ApiError(401, "UNAUTHENTICATED", message,
                    {"WWW-Authenticate": "Bearer"})


def forbidden(message: str = "没有执行该操作的权限") -> ApiError:
    """已认证但无权执行（403）。"""
    return ApiError(403, "FORBIDDEN", message)


def not_found(message: str = "目标不存在") -> ApiError:
    """目标账号或记录不存在（404）。"""
    return ApiError(404, "NOT_FOUND", message)
