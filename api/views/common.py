# -*- coding: utf-8 -*-
"""路由层公共小工具（Django 原生）：资源统一入库索引"""
from api.models import ResourceItem
from zhgou_zhiyan.core.utils import size_of


def register_resource(res_type, ref_id, name, owner_id, subject="",
                      tag_id=None, file_path=""):
    ResourceItem.objects.create(
        res_type=res_type, ref_id=ref_id, name=name or "", owner_id=owner_id,
        subject=subject, tag_id=tag_id, file_path=file_path,
        size_bytes=size_of(file_path) if file_path else 0)
