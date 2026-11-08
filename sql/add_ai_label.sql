-- ===== W6 F3 增强：AI 簇画像标签表（成员3 整项）=====
-- 产出：ml/llm_cluster_labels.py（--provider llm|template，幂等先删后写）
-- 用途：聚类分析页 clusters[].ai_label / ai_description / ai_tags；
--       无 API Key 时用 --provider template 的规则模板版，同样有值可演示。
-- 执行：ml/llm_cluster_labels.py 自己会建表（本文件仅用于手工初始化/查阅 schema）。

USE bikesched;

CREATE TABLE IF NOT EXISTS cluster_ai_label (
  method      VARCHAR(8)  NOT NULL COMMENT 'geo | flow（两种划分各自一套标签）',
  cluster_id  INT         NOT NULL COMMENT '簇号（geo=KMeans / flow=Louvain community_id）',
  label       VARCHAR(64)  NOT NULL COMMENT 'AI 画像短标签，如「居住通勤簇」',
  description VARCHAR(255) NOT NULL COMMENT '一句话画像，如「早 8 点租出均值 25.7 辆/站，晚高峰还车集中」',
  tags        VARCHAR(255) DEFAULT NULL COMMENT '特征词，逗号分隔：通勤,潮汐,居住区',
  model       VARCHAR(64)  DEFAULT NULL COMMENT '生成模型：llm:<model名> 或 template:v1',
  generated_at DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (method, cluster_id)
) ENGINE=InnoDB COMMENT='AI/模板生成的簇画像标签（W6 F3，成员3）';
