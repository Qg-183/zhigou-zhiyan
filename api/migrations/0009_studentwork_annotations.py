# -*- coding: utf-8 -*-
"""费曼作品时间轴批注：新增 annotations_json（空列表默认，向下兼容）"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0008_lecture_subject_videooutline_subject"),
    ]

    operations = [
        migrations.AddField(
            model_name="studentwork",
            name="annotations_json",
            field=models.JSONField(blank=True, default=list, null=True),
        ),
    ]
