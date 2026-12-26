# Lung3DShare 部署与使用

面向个人非商业研究、教学和同行交流。只上传已脱敏且获准分享的模型。管理员在网页手动上传，链接自动生效，持有者无需登录，能够保存完整文件。上传前请检查名称、CT 中的文字、结节名称和归档元数据。系统不会自动脱敏。

## 管理模型

在「设置」中填写最大存储容量（GB）。默认 10 GB，自动预留 0.5 GB，实际限额 9.5 GB。保存后对所有管理员会话生效，不能低于已用和已预留空间。此设置不更改云服务商的套餐或计费。选择七牛云可展开配置说明，连接凭据在 Vercel 设置。

点击名称改名，按回车或移开焦点保存，Esc 取消。点击表头切换排序方向。窄屏下点击「操作」展开菜单。「查看」直接打开「复制链接」对应的访客页面。没有分享链接的旧记录仍可由管理员预览。点击「更新链接」后，旧链接和旧二维码立即停止获取新下载地址，请重新复制链接或保存卡片。查看模型时，进度条显示已下载字节的比例，下载完成后开始解析。

手机端点击「分享」直接打开系统分享面板，不生成二维码。不支持系统分享时可使用「复制链接」。分享标题为「模型名称 · Lung3DShare」，摘要为「在线查看肺部三维模型」。微信决定实际展示样式。电脑端点击「分享」会直接复制二维码卡片，看到提示后即可粘贴到微信聊天框发送。如果浏览器无法复制图片，弹窗会提供保存卡片的选项。二维码在本机生成，卡片会显示模型名称，请先确认已脱敏。

## 可选的 SQLite 目录

在 Vercel Marketplace 连接 [Turso Cloud](https://vercel.com/marketplace/tursocloud/database)，使用独立的空数据库，尽量靠近 Vercel 函数区域。只给 Production 配置凭据。模型仍在原私有桶，登录限流使用 SQLite 的 lung_login 表。全站共用 5 分钟 10 次的额度，成功登录后清零。首次切换时从零计数，不导入旧计数。生产构建自动补建该表。确认旧版已停用后，SQLite 模式不再依赖桶内的 system/ 文件。数据库每个模型一行，明文保存随机 ID、字节数和分享令牌摘要，名称、原令牌和其他记录内容使用 AES-256-GCM 加密。访客按摘要查一行。

1. 使用空目录和已通过验收的专用私有桶。确认 Production 已注入 TURSO_DATABASE_URL 和 TURSO_AUTH_TOKEN。添加 LUNG_CATALOG_KEY（用 `openssl rand -hex 32` 生成，单独安全备份）和 LUNG_CATALOG=sqlite。后续部署始终保留同一密钥。
2. 确认 Vercel 系统变量 VERCEL_ENV 可用，部署新版。生产构建首次创建空表，后续部署检查已有表和密钥，旧版目录自动补齐容量字段。日志应出现「SQLite 目录已就绪」。不会读取或导入旧 JSON 目录。启用后不要切回旧目录，以免恢复旧链接。
3. 登录后点击「测试连接」和「核对容量」，再开始上传。为数据库单独配置备份。
4. 日常刷新和上传预留不列举存储桶。SQLite 在同一写事务里汇总文件字节数并预留容量，计入在途上传、删除保留期、上次核对发现的额外占用（包括残留的旧目录文件）。完成上传仍核实单个文件的实际大小。专用桶应只经本应用写入。桶外部变更、清理失败或删除保留期结束后，点击「核对容量」重新盘点和释放预留。

## 七牛云 Kodo 部署

使用独立私有桶，当前支持华东-浙江（cn-east-1）。服务端按 STORAGE_PROVIDER 选择存储，未设置时默认 r2。切换服务商不会迁移文件、目录或分享链接。

1. 在七牛 IAM 创建仅限该桶的两套凭据。管理员允许下载、获取 Metadata、列举、上传单文件和删除。读取用户只允许下载和获取 Metadata。保持桶私有。
2. 双击 [配置脚本](../scripts/setup-qiniu.command)，按提示输入空间名称和两组 IAM 凭据。脚本将配置写入仅本人可读写的 local/.env.qiniu，已有文件时不覆盖。该文件为明文，切勿分享或提交。运行 `npm ci` 后用 `npm run share:probe` 检查列举权限。`npm run share:qiniu` 会临时创建、下载并清理合成对象，不初始化目录。
3. 按下文 R2 部署第 1、2 步设置 Vercel 项目，正式地址确定后，将 APP_ORIGIN 添加到 local/.env.qiniu。值只含协议和主机，不加尾斜杠。七牛空间设置中添加跨域规则，允许该正式源的 GET、HEAD、POST，允许 Content-Type 请求头。根据实际跨域预检结果调整。无需打开公共读权限。
4. 运行 `npm run share:qiniu -- --init`。校验通过后才会在空桶创建目录。若失败保持上传关闭，核对跨域规则与 IAM。线上设置以下 Production 变量并重新部署。不要将 R2 的 UPLOAD_VERIFIED 用于七牛。
5. 在正式网页用脱敏测试包验证上传、链接重发、旧链接失效和手机浏览。私有下载走 S3 外网地址，外网流出流量可能另计费。存储限制不能限制流量费用。

| Vercel 变量 | 值 |
| --- | --- |
| STORAGE_PROVIDER | qiniu |
| QINIU_REGION | cn-east-1 |
| QINIU_BUCKET | 自己创建的私有空间名称 |
| QINIU_WRITE_KEY、QINIU_WRITE_SECRET | 管理员 AccessKey、SecretKey，分别设置 |
| QINIU_READ_KEY、QINIU_READ_SECRET | 只读 AccessKey、SecretKey，分别设置 |
| APP_ORIGIN、ADMIN_USER、ADMIN_HASH、SESSION_SECRET | 见下方通用账号配置，使用 npm run share:password 生成密码和会话密钥 |
| QINIU_UPLOAD_VERIFIED | 正式源跨域验收成功后填 yes |

七牛端使用限定文件名和字节数的短期表单凭证直传。服务端通过禁止覆盖的独占锁和 ETag 检查串行更新 JSON 目录。若函数异常中断后有残留 .lock 文件，系统会停止对应写入。先停写并确认没有在途更新，再由管理员核对并清理残留锁，避免覆盖并发变更。恢复目录使用下方恢复步骤，将环境文件换为 local/.env.qiniu。

## Cloudflare R2 部署

1. 从仓库根目录执行 `npm ci`。建议 Node.js 24。运行 `npm run build:share` 和 `npm run test:share`。构建脚本只输出管理页和查看器，不读取病例。
2. 在 Vercel 创建项目，使用仓库根目录，框架选 Other。根目录的 [vercel.json](../vercel.json) 配置构建命令和输出目录，函数入口为 [api/lung.mjs](../api/lung.mjs)。确定唯一正式域名，例如 `https://lung3dshare.example.org`。生产地址要允许访客打开，预览环境不要配置生产凭据。只上传 dist/share 无法运行 API。
3. 在 Cloudflare R2 新建空的 **Standard 私有专用桶**，禁用公开访问，不绑定公开域名。创建两套仅限该桶的 [对象凭据](https://developers.cloudflare.com/r2/api/tokens/)，分别为 Object Read only 和 Object Read & Write。不要授予账号管理权限。
4. 在桶的 [CORS 设置](https://developers.cloudflare.com/r2/buckets/cors/) 中添加下列规则，域名替换为正式地址。协议和端口也须匹配，不带路径和末尾斜线。

```json
[
  {
    "AllowedOrigins": ["https://lung3dshare.example.org"],
    "AllowedMethods": ["GET", "PUT", "HEAD"],
    "AllowedHeaders": ["Content-Type", "If-None-Match"],
    "ExposeHeaders": ["ETag"],
    "MaxAgeSeconds": 600
  }
]
```

5. 运行 `npm run share:password`，在密码管理器保存随机管理员密码。将下表的值配置到 Vercel Production。长期凭据使用 Secret 类型，避免放入客户端变量、代码、聊天或日志。变更配置后重新部署。

| 变量 | 内容 |
| --- | --- |
| APP_ORIGIN | 正式站点源，与 CORS 一致 |
| ADMIN_USER | 自定管理员用户名 |
| ADMIN_HASH、SESSION_SECRET | 密码脚本生成的两项，分别填写 |
| R2_ACCOUNT | Cloudflare 账号 ID，32 位十六进制 |
| R2_BUCKET | 专用桶名称 |
| R2_READ_KEY、R2_READ_SECRET | 只读凭据的 Access Key ID 和 Secret Access Key |
| R2_WRITE_KEY、R2_WRITE_SECRET | 读写凭据的 Access Key ID 和 Secret Access Key |
| UPLOAD_VERIFIED | 真实存储验收通过后才设为 yes |

6. 本地只需为检查脚本提供 APP_ORIGIN 和六项 R2 变量。可通过本地安全环境注入后执行 `npm run share:check`，或存入仅本人可读的 `local/.env.share`，使用下列命令。不要提交此文件。

```sh
node --env-file=local/.env.share scripts/share-check.mjs
```

脚本写入随机命名的合成测试对象，检查浏览器跨域、错误大小被拒绝、禁止覆盖、只读凭据无法写入及目录版本检查。测试结束清理临时对象。首次运行只在空桶创建目录，已有目录不会覆盖。若失败，请保留上传关闭状态，尤其不能跳过签名大小检查。变更桶、密钥或域名后重新检查。

7. 通过后配置 UPLOAD_VERIFIED=yes 并部署。使用无个人数据的测试包完成上传。用隐私窗口打开链接，核对三维、CT、改名、链接重发和旧链接失效。用真机验证 iOS Safari 和 Android Chrome 的竖屏、横屏、双指缩放、图层、CT 翻层和保存视图。记录首次打开耗时和最大可用模型。仅通过本地回放不能证明真实网络与 R2 配置可用。

## 日常使用

- 管理入口为站点根路径。同一管理员账号可在手机和电脑同时登录，服务端不设固定到期时间。登录和加载模型列表时，浏览器会收到保存期为 400 天的 Cookie，实际保留时间取决于浏览器。清除网站数据或长期未访问后可能需要重新登录。退出仅清除当前浏览器的登录状态，更换管理员密码哈希或会话密钥会使所有设备的旧会话失效。请仅在可信设备上登录。若 Cookie 泄露，退出无法使已复制的凭据失效，请立即更换会话密钥。
- 5 分钟内连续失败 10 次会暂时限制登录。更换密码时重新运行密码脚本，同时更换哈希和会话密钥。
- 上传前在本机检查归档结构，单包最多 500 MB，沿用现有查看器限制。完整文件从浏览器直传 R2，上传签名有效 10 分钟。待确认记录在中断后可手动确认，文件未传完时删除记录后重试。
- 分享地址为 `/#` 加 12 位随机英文字母，区分大小写。旧版 32 位分享码不再可用。浏览器不会在首页请求中发送 # 后的分享码。页面加载后通过 POST 请求体验证分享码，请勿记录请求体。手机预览时再次点击当前的「图层」「肺段」或「结节」按钮可收起面板。旧版管理员预览地址仍需登录。更新链接可阻止旧链接申请新地址，已签发地址仍有最多 5 分钟有效期。无法收回已加载内容。切勿公开存储桶或分享日志。
- JSON 模式下，普通刷新读取一份私有目录，搜索排序在本机执行。每次上传和手动核对会分页列出桶内对象。列表含在途预留、未关联文件与约 3 MB 系统空间。删除会先撤销访问，再清理文件。为防旧上传地址重复使用，最近上传的记录可能预留到申请后 15 分钟，届时再次核对。删除失败时点击核对重试。
- 9.5 GB 是默认应用限额。不要通过其他客户端写入该桶，另行留意同账号其他桶、未完成的分段上传与请求费。按两个本机样本均值估计可存约 278 例。每月看 100～1,000 次约从 R2 传输 3.4～34.1 GB。实际收费以 [R2 价格](https://developers.cloudflare.com/r2/pricing/) 和 [Vercel 套餐](https://vercel.com/pricing) 为准。

## 故障恢复

以下恢复步骤仅适用于 JSON 模式。目录在 system/index.json，两份轮换快照在 system/backup-0.json 和 system/backup-1.json。快照包含敏感链接信息，不能公开。它们仅保留近期目录变更，不备份模型文件。应另存原始模型。

停止管理写入，等待在途上传结束，先从私有桶安全备份 system 目录。运行以下命令预览从最近有效快照能恢复的模型数量。

```sh
node --env-file=local/.env.share scripts/share-recover.mjs
```

仅在确认原目录丢失且预览正确时，追加 `--apply`。恢复工具拒绝覆盖现存目录。若目录损坏但仍存在，应先保留副本并检查原因。恢复后所有分享关闭，只恢复存在且大小匹配的已完成记录。回到后台核对容量并逐个确认，再重新分享。未关联文件计入容量，不自动删除。

## 本地验证

```sh
npm run build:share
npm run test:share
npm run test:share:browser -- local/samples/可信模型.lung3d
npm run build:web
npm run test:web -- local/samples/*.lung3d
```

浏览器回放使用本机 Chrome，所有页面请求在测试内拦截。测试目录和凭据为内存模拟，不需要生产账号。离线单文件构建仍输出到 dist/web/index.html。
