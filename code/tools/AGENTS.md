# AGENTS.md · 上品一条龙运行时入口

> 任何 agent 接手本目录前，**先读完本文件**，再动手。
> 本文件是入口，不是规则正文：规则、坑、流程在 Obsidian 库（第 3 节）。数字和参数一律现查（第 4 节）。
> 最后核实：2026-12-02

---

## 1. 两条命令，先跑再问

```bash
cd "C:/Users/Administrator/WorkBuddy/2026-09-22-11-37-41/edge-bridge/tools"
export PYTHONIOENCODING=utf-8          # Windows PowerShell: $env:PYTHONIOENCODING='utf-8'

python doctor.py          # ① 换机器体检：能不能跑、缺什么、怎么修（只读）
python preflight_env.py   # ② 深度自检：首行 "ready": true 才能往下（只读）
```

**两个都绿了才允许碰线上。** 任何一个红，先修环境：读 `fatal` 里那一项，按 `doctor.py` 的提示修，不要「先跑跑看」。

---

## 2. 换机器 / 换用户名：只改一个文件

路径全部集中在 `paths.py`（单一配置源），优先级：环境变量 → 自动探测 → 内置默认。

```bash
python paths.py            # JSON：每项路径 + 来源（env/probe/default/missing）
python doctor.py --fix-env # 打印要设哪些环境变量
```

- 换机器最容易错的一项是 `DSH_PYTHON`：体检用的解释器和实际跑批的不是同一个，最难查。
- 设错了不会被静默忽略：`paths.py` 标 `env_bad`，`doctor.py` 直接报 `✗`。
- 本机 python 目录名是 3.13.12，实际版本不同，别拿目录名当版本号。

---

## 3. 规则与操作正文在 Obsidian 库（不要在本目录找）

本目录是**代码**。规则、踩坑、操作流程全在库内 `C:\Users\Administrator\Desktop\obisidian\obisidian\`：

| 想知道什么 | 读哪篇 |
|---|---|
| 全部运营铁律（现行规则） | `身份与记忆/上品规则.md` |
| 一条规则为什么这么定、改过几次 | `身份与记忆/上品规则-依据与变迁.md` |
| 踩过的坑（**务必读，否则会重犯**） | `经验-踩坑手册.md` |
| 从货源编号建新品 | `操作-从货源编号新建宝贝.md` |
| 一条龙主流程 | `操作-阿奇索上品一条龙.md` |
| 已上架商品只改一处 | `操作-阿奇索单阶段重入调用.md` |
| 易店标题 / 描述文案 | `项目-易店共享号与链接直充文案库.md` |
| 抓闲鱼对标（先读文案库「哪些不能抄」） | `xyh_resolve_and_dump.py` / `xyh_dump_items.py` |
| 库怎么维护、规则怎么登记 | `规则-知识库元约束.md` |
| 全库索引 | `长期记忆.md` |

---

## 4. 硬闸在代码里，不要绕过

阈值（利润率、成本上限、售价上限、自动改价区间）的唯一来源是 `alds_dict.PRICING`，需要时现查，别信任何文档里抄的数字：

```bash
python -c "import alds_dict as D, json; print(json.dumps(D.PRICING, ensure_ascii=False, indent=1))"
```

不涉及数字、但同样会中止的闸：

| 闸 | 触发 | 显式放行的方式 |
|---|---|---|
| 描述素材 | 未给 `--desc` 且详情文字太少 | `--allow-default-desc` |
| 买家填写项 | 直充但推断不出填写项 | `--recharge-types` |
| 主图档位 | 默认只展示最高档；单位混杂/并列即失败关闭 | `--main-image-sku-mode all` |
| 不亏本 | 任一档售价低于进价 | 无 |

买家文案里永不出现：`限价`、到账时效承诺、「官方正品/授权」类不可靠背书。

---

## 5. 改完代码要跑的验证（看退出码）

```bash
# 业务回归（在 tools/ 下）
python tests/run_golden.py        # 退出码 0
python tests/mutate_check.py      # 退出码 0
python _test_alds_kit.py          # 与 11-14 重构前的代码备份比对；固定 3 处价格差异来自 11-25 改分档定价，其余必须 0 差异
python onepipe_guard.py --inspect --gid <商品ID>   # 只用于线上商品

# 知识库（任意目录）
python C:/Users/Administrator/.workbuddy/tools/adb/check_vault.py     # 退出码 0
python C:/Users/Administrator/.workbuddy/tools/adb/check_doc_code.py  # 退出码 0
```

两个知识库检查都要跑：`check_vault.py` 只证明「结构合格」，`check_doc_code.py` 才管文档与代码是否一致。

---

## 6. 常见故障对照

| 症状 | 原因 | 处理 |
|---|---|---|
| `doctor.py` 报 bridge ✗ | Edge 没开 / 扩展禁用 / 代理劫持 | 开 Edge + `edge://extensions` 启用；`curl` 必须加 `--noproxy '*'` |
| sops 解密失败 | age 私钥与加密文件不配对 | 换机器时最常见；确认拷的是同一对密钥 |
| `UnicodeDecodeError: 'gbk'` | 子进程输出含非 GBK 字节 | 子进程统一 `encoding="utf-8", errors="replace"` |
| 主图没换 / 旧图残留 | 只改了标题没重生主图 | 单阶段调 `phase_main_image` + `strip_template_images(gid, <旧URL>)` |
| 标题档位不对 | 用了货源名里的档位 | 走 `deploy._copy_title`，入口 `--title-sku-mode {highest,all}` |
| 草稿发布报「类目检查限制」 | 模板类目与商品不符 | 换模板线路重发；失败草稿用 `DeleteDraft` 清掉 |

---

## 7. 边界（不要越线）

- **无删除 API**：废弃商品壳子只能 Agiso 网页手工删。
- **主图逐字核验需要视觉能力**：看不了图时只能标「待人工核验」，**不得声称已核验**。
- **并发无锁**：多个 agent 同时跑会互相覆盖 spec 与线上商品。
- **`deploy.py --go` 不用于「只改标题」这类返工**：会重生主图、清掉核验章、留下旧主图。返工走 `操作-阿奇索单阶段重入调用.md` 的单阶段调用。
- **`--dry` 只写 `spec_preview_<pno>.json`**，不覆盖生产 spec。

---

## 8. 已固化的提速命令 `fastlane.py`

这些步骤已确认「机械、可枚举、不需要判断」，**先看这里，别再手工重做一遍**：

```bash
python fastlane.py add    --brand "UC网盘超级会员" --tier 1天 --label 手机号      # 一句话上品（默认预演）
python fastlane.py check  --gid <GID> [--gid <GID2>] [--fix]                    # 验收 + 自动返工
python fastlane.py new    --pno <PNO> --title "..." [--go]                      # 新建宝贝（默认预演）
python fastlane.py prep   --gid <GID> --pno <PNO> --name "..." --label 手机号     # 单件出图
python fastlane.py ship   --gid <GID> --png out_layered/<GID>_final.png          # 上传+清旧图+登记
python fastlane.py batch-prep --jobs jobs.json                                   # 多件并行出图
python fastlane.py batch-ship --jobs jobs.json                                   # 多件串行上线+统一验收
python fastlane.py title  "标题文本"                                             # 标题字节预算
python fastlane.py attach --gid <GID>                                            # 混源参数 key 修复
```

- `check --fix` 只自动修机械项（商品在线、擦亮、直充 attach、清单外的残留旧图）。**不会替你动**：主图对不对（要看图）、描述写什么、SKU 改名（会重排 skuId）、换不换货源。
- 主图怎么出、能不能用生图 API：以库里的 `上品规则.md`「主图最高铁律」为准。本文件曾抄过一版旧口径并造成误导，所以不再在这里复述。

### 批量建品 `batch_new.py`

多件新建用它，别逐件手敲 `create_from_pno.py --go`（每件都会重跑 preflight，且巡检不汇总）：

```bash
python batch_new.py 95425:15232:埋堆堆 95425:15234:埋堆堆    # 命令行：acct:pno:keyword
python batch_new.py --file items.txt --dry --skip-env          # 配置文件（每行 acct:pno:keyword）；只预演
```

- **不并行**：会撞阿奇索 API 限流和草稿箱/标题竞争。
- 每件独立 try/except，末尾统一巡检并汇总成败；单件覆盖 title/desc 用配置文件行内 JSON。

---

## 9. 同一套操作做到第 3 次 → 主动提议做成命令

这是 agent 的主动义务，不等用户提。第 3 次做同一套操作时停下，提议固化成命令，并带量化（现在每次 X 分钟 → 固化后 Y 秒）。只固化机械步骤，判断和决策不固化。固化后写进本节和库里的 `操作-*.md`，否则其他 agent 下次还是手工。正文见库里的 `操作层规范.md` §八。
