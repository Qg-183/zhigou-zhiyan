# -*- coding: utf-8 -*-
"""Luna 图谱升级：教师修订留痕（reason/is_deleted/is_auto_bridged）、
节点教师微调保护（is_teacher_edited）、草稿/发布隔离快照表。"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("api", "0005_askrequest"),
    ]

    operations = [
        migrations.AddField(
            model_name="knowledgerelation",
            name="reason",
            field=models.CharField(default="", max_length=128),
        ),
        migrations.AddField(
            model_name="knowledgerelation",
            name="is_deleted",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="knowledgerelation",
            name="is_auto_bridged",
            field=models.IntegerField(default=0),
        ),
        migrations.AddField(
            model_name="knowledgetagext",
            name="is_teacher_edited",
            field=models.IntegerField(default=0),
        ),
        migrations.CreateModel(
            name="KnowledgeGraphSnapshot",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("subject", models.CharField(default="计算机", max_length=32)),
                ("class_name", models.CharField(blank=True, default="", max_length=64)),
                ("version", models.IntegerField(default=1)),
                ("graph_data", models.JSONField(default=dict)),
                ("sync_note", models.CharField(blank=True, default="", max_length=128)),
                ("published_by", models.IntegerField(default=0)),
                ("published_at", models.DateTimeField(auto_now_add=True)),
                ("is_active", models.IntegerField(default=1)),
            ],
            options={
                "db_table": "knowledge_graph_snapshots",
                "ordering": ["-version"],
            },
        ),
    ]
