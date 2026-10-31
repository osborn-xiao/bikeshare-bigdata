#!/usr/bin/env bash
# ES 8.19.23 单节点安装（VM 上以 hadoop 用户运行，幂等：已装的步骤自动跳过）。
#
# 用法（VM 上）：
#   bash etl/es/install_es.sh
#
# 设计要点：
#   - ES 8.19.23 tarball：elastic 官方直链（目录页 404 不代表文件不可下，实测可用）；
#     IK 8.19.23：infinilabs 官方发布服务器（GitHub release 资产与 Maven 上都拿不到，
#     release.infinilabs.com 实测可达，插件版本必须与 ES 完全一致）。
#   - network.host 绑 127.0.0.1：本机经 SSH 隧道 9200 访问，同时 ES 以开发模式启动，
#     不强制 bootstrap 检查（VM 的 vm.max_map_count=65530 且无 sudo，开发模式下无需调）。
#   - heap 512m：VM 共 7.9G，Hadoop/Spark/MySQL 已占 ~3.5G，512m 够 869 万小文档索引与查询。
#   - 数据/日志放 /home/hadoop/es-data、es-logs（家目录磁盘 66G 空闲），重装不丢索引。
set -euo pipefail

ES_VERSION=8.19.23
DL_DIR=/home/hadoop/downloads
ES_TARBALL=$DL_DIR/elasticsearch-$ES_VERSION-linux-x86_64.tar.gz
IK_ZIP=$DL_DIR/elasticsearch-analysis-ik-$ES_VERSION.zip
ES_HOME=/home/hadoop/es
URL_ES="https://artifacts.elastic.co/downloads/elasticsearch/elasticsearch-$ES_VERSION-linux-x86_64.tar.gz"
URL_IK="https://release.infinilabs.com/analysis-ik/stable/elasticsearch-analysis-ik-$ES_VERSION.zip"

mkdir -p "$DL_DIR"

# 1. 下载（-c 断点续传，重跑不重复下）
if [ ! -f "$ES_TARBALL" ]; then
  echo "[install_es] 下载 ES $ES_VERSION ..."
  wget -c -q --show-progress "$URL_ES" -O "$ES_TARBALL"
fi
if [ ! -f "$IK_ZIP" ]; then
  echo "[install_es] 下载 IK $ES_VERSION ..."
  wget -c -q --show-progress "$URL_IK" -O "$IK_ZIP"
fi

# 2. 解压（es 符号链接指向具体版本目录，升级时只换链接）
if [ ! -d "/home/hadoop/elasticsearch-$ES_VERSION" ]; then
  echo "[install_es] 解压 ..."
  tar -xzf "$ES_TARBALL" -C /home/hadoop
fi
ln -sfn "/home/hadoop/elasticsearch-$ES_VERSION" "$ES_HOME"

# 3. 配置
mkdir -p /home/hadoop/es-data /home/hadoop/es-logs
cat > "$ES_HOME/config/elasticsearch.yml" << 'YAML'
cluster.name: bikesched
node.name: node-1
path.data: /home/hadoop/es-data
path.logs: /home/hadoop/es-logs
network.host: 127.0.0.1
http.port: 9200
discovery.type: single-node
xpack.security.enabled: false
xpack.security.http.ssl.enabled: false
YAML

# heap 512m：ES 8 自带 jvm.options 的堆行是注释（默认吃 50% 内存），
# 用官方支持的 jvm.options.d 覆盖目录设置，绝对不要让它默认到 4G
mkdir -p "$ES_HOME/config/jvm.options.d"
printf -- '-Xms512m\n-Xmx512m\n' > "$ES_HOME/config/jvm.options.d/heap.options"

# 4. IK 插件（幂等）
if "$ES_HOME/bin/elasticsearch-plugin" list 2>/dev/null | grep -q analysis-ik; then
  echo "[install_es] IK 插件已安装，跳过"
else
  echo "[install_es] 安装 IK 插件 ..."
  "$ES_HOME/bin/elasticsearch-plugin" install --batch "file://$IK_ZIP"
fi

echo "[install_es] 安装完成。启动命令："
echo "  $ES_HOME/bin/elasticsearch -d -p /home/hadoop/es-data/es.pid"
echo "验证：wget -qO- http://127.0.0.1:9200 | head -c 300"
