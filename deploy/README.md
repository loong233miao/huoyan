> 火眼阿里云 ECS 生产部署配置（Docker Compose + Caddy 自动 HTTPS + 访客隔离）。

# 火眼 · 阿里云 ECS 部署

此配置在 Linux ECS 上运行现有火眼完整版（FastAPI + SQLite）。Caddy 负责 HTTPS，火眼使用现有的口令入口及访客数据隔离。本地火眼和 AgentArts 项目不变，云端的报告、口令和可选模型配置保存在独立的 Docker 卷中，不会导入本地资料。

## 1. 准备服务器与域名

- 建议使用 Ubuntu 24.04 LTS x86_64，有公网 IPv4，至少 2 vCPU、4 GiB 内存。安装 [Docker Engine 和 Compose 插件](https://docs.docker.com/engine/install/ubuntu/)；确认 `sudo docker compose version` 能执行。
- ECS 安全组入方向开放 TCP 80、443；TCP 22 只对管理者来源 IP 开放，不开放 8766。确认系统防火墙和已有服务不会拦截或占用 80/443。
- DNS 添加 A 记录，例如 `huoyan.example.com` 指向 ECS 公网 IPv4；没有可用 IPv6 时不要保留错误的 AAAA 记录。中国大陆站点上线前确认域名备案和阿里云接入状态。
- 云端构建需要能访问镜像仓库、Debian 软件源和 PyPI；如下载失败，使用可访问的可信镜像源或提前构建并传输镜像，不要关闭 TLS 校验。

## 2. 上传和启动

从本机上传部署包（将示例用户和地址替换为实际值）：

```powershell
scp .\outputs\huoyan-aliyun-deploy.tar.gz ubuntu@<ECS公网IP>:~/
ssh ubuntu@<ECS公网IP>
```

在 ECS 上执行：

```bash
mkdir -p ~/huoyan-ecs
tar -xzf ~/huoyan-aliyun-deploy.tar.gz -C ~/huoyan-ecs
cd ~/huoyan-ecs
cp deploy/.env.example deploy/.env
nano deploy/.env
```

把 `HUOYAN_DOMAIN` 改为真实域名，只填域名，不加 `https://` 或端口。保存后运行：

```bash
sudo docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait
sudo docker compose --env-file deploy/.env -f deploy/compose.yml ps
curl -sS -o /dev/null -w '%{http_code}\n' https://你的域名/api/status
```

最后一条应返回 `401`，表示外网 HTTPS 已连接且网站需要口令。在服务器终端查看自动生成的口令（不要公开粘贴输出）：

```bash
sudo docker compose --env-file deploy/.env -f deploy/compose.yml exec app cat data/runtime/sharing/config.json
```

打开 `https://你的域名`，输入 `username` 和 `password`，体验示例报告、上传公开 PDF 和原文定位。默认无需模型密钥即可用规则模式；实时 AI 需要另行配置并实测，不能把本机的 `data/runtime` 整个复制上来。该部署供受信访客使用，不要移除口令来开放匿名 PDF 上传。

新实例的全市场目录从空库开始。需要同步时，运行 `sudo docker compose --env-file deploy/.env -f deploy/compose.yml exec app python -m scripts.sync_catalog`；需能从 ECS 访问巨潮资讯，且同步可能持续一段时间。

## 3. 日常操作

- 看日志：`sudo docker compose --env-file deploy/.env -f deploy/compose.yml logs --tail=100 app gateway`。
- 更新源码后执行：`sudo docker compose --env-file deploy/.env -f deploy/compose.yml up -d --build --wait`。
- 停止：`sudo docker compose --env-file deploy/.env -f deploy/compose.yml down`。不要加 `-v`，否则会删除报告、口令和证书卷。
- 首次上线请从另一台设备核验 HTTPS、登录及报告操作。站点启动与证书签发不是同一个检查；若容器正常但浏览器无法访问，检查域名解析、80/443 入站及网关日志。
