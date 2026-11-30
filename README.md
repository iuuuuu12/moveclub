# 今天你练了嘛 · MOVE CLUB

这是我维护的个人运动打卡项目。网页支持账号密码注册和登录、训练记录、圈子与消息。网站前台和独立管理员页面随项目一起运行。

## 在自己电脑上运行

1. 安装并启动 Docker Desktop，确认 `docker compose version` 能显示版本。
2. 安装 Python 3。克隆 GitHub 仓库：

   ```bash
   git clone https://github.com/iuuuuu12/moveclub.git
   cd moveclub
   ```
3. 在终端或 PowerShell 进入项目目录，依次运行：

```bash
python3 scripts/local.py init
python3 scripts/local.py migrate
python3 scripts/local.py start
```

Windows 上如果 `python3` 无法识别，把每条命令里的 `python3` 换成 `py -3`。首次启动需要下载 Docker 镜像和 Python 依赖。

打开 [http://127.0.0.1:8790/](http://127.0.0.1:8790/)，注册自己的测试账号。本机首次运行会生成独立的数据库配置和空用户库。网页只在本机开放，浏览器请求由 Python 后端处理，数据库由 Docker Compose 管理。

管理后台在 [http://127.0.0.1:8790/admin](http://127.0.0.1:8790/admin)，需要单独配置的管理员账号。

## 日常使用

```bash
python3 scripts/local.py status
python3 scripts/local.py stop
python3 scripts/local.py start
python3 scripts/local.py backup
```

日常启动只需要 `start`。数据库结构有更新时，先运行 `migrate`。停止容器会保留数据库。运行配置和备份仅存于本机。

## 项目结构

- `web/` 网页和管理后台
- `server/` Python 业务后端
- `cloudbase/migrations/` PostgreSQL 迁移
- `scripts/local.py` 初始化、启动、停止和备份
- `compose.yaml` 本机 Docker 配置，`compose.platform.yaml` 是服务器部署模板

- `miniprogram/` 微信小程序代码，目前保留为独立客户端。小程序所用的 AppID 和后端地址需要用自己的配置。
- `tests/` 自动验证脚本
- `assets/` 品牌素材
- `docs/` 第三方素材许可声明
