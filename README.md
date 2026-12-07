# 霜线 · 市郊园区玻璃步桥结露开放交班

霜岸园区的教学步桥有东、西两端和单独登记的玻璃片区。过去总务只签一张湿度表，擦拭后的复查时间难追、单端封闭后另一端仍可能提交开班、气温变化也没有记录。本服务把当前片区时窗、条件结露模型、擦后的现场表面和两桥头实物确认写入同一开班凭据。数据和门槛均为合成教学演示。

| 身份 | 工作 |
|---|---|
| operator | 开交班窗口，登传感器、擦拭后复查、两桥头检查 |
| admin | 录结露历史和独立签开放 |
| viewer | 查片区、传感器、风险和签发 |

1. 08:00 安排 `SB-PANE-1` 玻璃段复查。
2. 08:03 记表面温度 7 °C、露点 9 °C，模型显示待持留。
3. 08:05 擦拭初轮，08:15 仍见两处湿迹。
4. 08:17 再擦，08:27 跟进无湿迹，重录气象样本。
5. 08:31 看见东端通道临时关，保留现状。
6. 08:33 东边恢复通行并补查，西边随后确认。
7. 08:40 主管核对新风险报告、擦派签与两个桥头编号，批准交班。

## 启动与接口

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

使用 `docker compose port gateway 80`、`GET /health`、`GET /openapi.json`。通过 `POST /auth/login` 的 `username`、`password` 获取 Bearer Token。演示账号 `admin`、`operator`、`viewer` 对应密码 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

`GET /glass-spans` 看片区； `POST /span-checks` 建窗，子路由 `/window` 和 `/transition` 登环境并提交模型。 `/wipe`、`/gate-heads` 写现场两类证据，再由管理员在 `/opening` 签放。 `GET /jobs/{id}` 与 `GET /span-checks/{code}` 查回执，后者含 `risk` 判读（`signable`、`stop`、`pending`、`signed`）。

**探头版本与校准偏移。** `GET /glass-spans/{code}/probes` 查该段探头版本；`POST /glass-spans/{code}/probe-switch` 记录一次性换探头（`ref`、`version`、`calibration_offset_c`，可附旧探头 `old_calibration_offset_c`）。换探头后：

- 历史参考窗按 `probe_version` 隔离，模型只用当前探头版本的归档；旧探头读数不能混入当前风险。
- 旧版风险报告与排队中的任务立即失效，不能再用于签发。
- 已经签发的开放单冻结当时概率与探头版本，换探头不回写。
- 同一换探头请求重试是幂等的，第二次不同的换探头会被拒绝。

报告中断后重试沿用同一任务（以 `check + 最新读数 + 探头版本` 去重），不会重复追加；完成后仍回到与当前读数匹配的那份结果。任一探头版本的历史样本不足两类各 12 条或缺少两种前置状态时模型拒算，`risk` 判为 `stop`。

| 技术 | 职责 |
|---|---|
| Python 3.12 / FastAPI | 观察、擦拭、通道签单 |
| scikit-learn | 标准化条件逻辑回归 |
| PostgreSQL | 片区、现场样本、签放 |
| Redis / Nginx | 心跳和网关 |
| Docker Compose | 五服务 |

`.env.example` 含端口、数据库、JWT、样例开关。初入 seed 可覆写 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，关闭用 `SEED_DEMO=false`。本机在 `backend/` 安装依赖，设 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 后分别运行 `uvicorn main:app` 和 `python -m core.queue_worker`。

按当前已湿与否、表层和露点间距、气温和露点差、风速估计下一窗是否结露。适合同段历史的两个类别，输入不足拒算；历史窗必须与当前探头版本一致。现场开班还要求重擦后等待够时、复查无水痕、新气候并预测小于 0.45、双端开放。 `Side`、`GateState` 见 `backend/domain/contracts.py` 与迁移 020。MIT License，见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                     FastAPI 应用、业务处理和后台任务
│   ├── main.py                  应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile               构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt         Python 依赖清单
│   ├── core/                    运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py            读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py       登录和身份查询接口
│   │   ├── jobs.py              后台任务入队与状态查询
│   │   └── queue_worker.py      从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                  步桥玻璃区段、结露估计、擦后复查和双桥头签认
│   │   ├── routes.py            业务 API 的路由入口
│   │   ├── span_registry.py     登记玻璃片区及观察指标
│   │   ├── transition_model.py  根据条件估计结露状态转移
│   │   ├── probes.py            一次性换探头版本、校准偏移与旧版报告失效
│   │   ├── wipe_windows.py      记录擦拭及允许复查时窗
│   │   ├── access_heads.py      核对东西桥头的现场开闭状态
│   │   ├── tasks.py             为 worker 注册本项目的异步任务
│   │   └── seed.py              准备业务演示数据
│   ├── migrations/              按编号执行的 PostgreSQL 迁移，覆盖玻璃桥观测和除露开班记录
│   │   └── 001_core.sql         创建账号、审计事件和任务队列表
│   └── scripts/                 演示环境初始化命令
│       └── seed_demo.py         初始化演示账号并导入业务样例
├── gateway/                     Nginx 网关配置
│   └── default.conf             转发 HTTP 请求到 API，并限制登录频率
├── .env.example                 本地启动所需的环境变量示例
└── docker-compose.yml           编排网关、API、worker、PostgreSQL 与 Redis
```
