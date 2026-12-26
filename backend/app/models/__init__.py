"""导入全部 ORM 模型以完成 Base.metadata 注册。"""

from app.models import approval, entities, notification, reservation, resource, teaching  # noqa: F401
