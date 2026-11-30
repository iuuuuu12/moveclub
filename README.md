# 今天你练了嘛 · MOVE CLUB

一个以网页为主要入口的运动打卡项目。你可以保存自己的运动记录，也可以把指定记录分享给一起训练的人。

## 项目解决什么问题

健身照片、运动时长和训练感想容易散落在相册、备忘录和群聊里，回头查找或统计时很麻烦。MOVE CLUB 把训练照片、时长和备注保存在同一条记录里，并允许为每次打卡单独选择可见范围。一个人可以用它记训练日志，有训练伙伴时也可以在圈子里互相查看进度。

## 主要功能

| 功能 | 说明 |
| --- | --- |
| 账号 | 使用用户名和密码注册、登录。注册后可保存恢复码，用来找回账号。默认本地配置关闭微信登录，网页注册无需手机号。 |
| 运动打卡 | 上传训练照片，填写运动项目、时长和备注。一天可以记录多次训练，也可以查看个人记录、累计时长和训练计划。 |
| 分享范围 | 单次打卡可设置为仅自己可见、分享给所有可发布圈子，或只分享给选定的圈子。 |
| 圈子与好友 | 创建或加入运动圈子。圈友可以对圈内打卡点赞、评论，也可以在圈内聊天。添加好友后支持私信。 |
| 独立管理后台 | 管理员通过 `/admin` 管理用户、圈子和反馈，查看操作记录。 |

## 安装方法

需要安装 Git、Python 3 和带有 Docker Compose v2 的 Docker。macOS 和 Windows 可安装并启动 Docker Desktop，Linux 可使用 Docker Engine 和 Compose 插件。首次启动需要联网下载 Docker 镜像和 Python 依赖。克隆私有仓库时，需要先用已获授权的 GitHub 账号登录。

```bash
git clone https://github.com/iuuuuu12/moveclub.git
cd moveclub
docker compose version
python3 scripts/local.py init
python3 scripts/local.py migrate
python3 scripts/local.py start
```

Windows 上如果 `python3` 无法识别，将命令里的 `python3` 换成 `py -3`。首次运行会生成独立的本机配置 `.env.local`，并通过 Docker 启动网站、PostgREST 和 PostgreSQL。用户账号和训练记录从空库开始。

## 使用方法

1. 打开 [http://127.0.0.1:8790/](http://127.0.0.1:8790/)，选择「创建账号」，填写昵称、用户名和密码。圈子邀请码选填。保存注册后显示的恢复码。
2. 打开打卡表单，上传 JPG 或 PNG 格式的训练照片（最大 5 MB），填写运动项目和分钟数，按需添加备注。选好发布范围，点「发布打卡」。
3. 在「练迹」中查看运动记录。想和其他人一起记录时，可以先创建或加入一个圈子，再在打卡时选中该圈子。
4. 已配置管理员账号时，可以打开 [http://127.0.0.1:8790/admin](http://127.0.0.1:8790/admin) 登录管理后台。首次安装没有预设管理员，普通注册账号只能使用网站前台。

配置好后，日常启动只需要运行 `start`。更新代码后如果新增了数据库迁移，先执行 `migrate` 再启动。

| 操作 | 命令 |
| --- | --- |
| 启动网站 | `python3 scripts/local.py start` |
| 查看容器状态 | `python3 scripts/local.py status` |
| 停止网站并保留数据 | `python3 scripts/local.py stop` |
| 导出数据库备份 | `python3 scripts/local.py backup` |

## 输入输出示例

以一个刚注册的普通用户为例，在打卡表单中填写以下内容。

| 输入项 | 示例 |
| --- | --- |
| 训练照片 | 一张小于 5 MB 的 PNG，可用仓库里的 `tests/fixtures/avatar.png` 试跑 |
| 运动项目 | 快走 |
| 运动时长 | 30 分钟 |
| 备注 | 下班后绕公园一圈 |
| 发布范围 | 仅自己可见 |

提交后，「练迹」中会出现一条「快走 · 30 分钟」的记录，详情中可以查看照片和备注。对这个刚注册的用户，个人统计会显示 1 次打卡、累计 30 分钟。其他账号无法查看这条记录。

网页对应的 `POST /api/posts` 返回 HTTP 201。下面是响应中的两个字段，`postId` 由数据库生成。

```json
{
  "postId": 1,
  "circleIds": []
}
```

## 项目结构

- `web/` 网页前台和独立管理后台
- `server/` Python 后端
- `cloudbase/migrations/` PostgreSQL 数据库迁移
- `scripts/local.py` 本机初始化、启动、停止和备份
- `compose.yaml` 本机 Docker Compose 配置，`compose.platform.yaml` 是服务器部署模板
- `miniprogram/` 微信小程序客户端源码，可单独配置 AppID 和后端地址
- `tests/` 测试和演示图片，`assets/` 品牌素材，`docs/` 第三方素材许可声明
