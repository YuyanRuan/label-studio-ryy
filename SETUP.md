# Tile 质控标注：Windows 从零安装指南

给第一次在自己电脑上搭这套环境的人。照顺序做，大约 20 分钟。装好以后的日常操作看同文件夹的 `README.md`。

## 0. 你会拿到两样东西

1. **这个文件夹 `label_studio_tile_qc\`**：启动脚本、标注界面配置、任务文件、浏览器翻页脚本。放在哪都行。
2. **图片数据**。它必须保持这个目录结构，上面那层就是"数据根目录"，放在哪个盘都行：

   ```
   <数据根目录>\
     00_artifacts\
       pooled_patches\
         DAPI\             第一轮 raw 图
         _round2_rare\     第二批
         DAPI_comb\        左原图、右叠分割轮廓的拼图
   ```

   任务文件里写的是相对根目录的路径（`00_artifacts/pooled_patches/...`），所以根目录可以换，里面的结构不能动。

## 1. 装 Python 和 Label Studio

1. **先看现有的 Python 版本**：cmd 里输入 `python --version`。
   - 3.10、3.11、3.12：可以直接用，跳到第 2 步。（本机实测是 3.12）
   - 3.13 及以上（比如 python.org 首页的最新版 3.15）**也不要用**：比 Label Studio 1.23 新，
     装依赖时容易遇到"没有现成安装包、pip 去编译源码、找不到编译器"的报错（日志里有 `mesonpy`、
     `cl`、`gcc`、`ninja` 之类的字样）。同样改用 Anaconda，见下一条。
   - 3.9 及以下（比如 3.7）**不能用**：在它上面 `pip install label-studio` 不会报错，而是悄悄装一个几年前的老版本，
     界面和这里写的对不上。不用卸载老 Python，另外装一个 [Anaconda](https://www.anaconda.com/download)
     或 Miniconda（默认位置即可），两者互不影响；之后的命令都在开始菜单的 **Anaconda Prompt** 里执行。
   - 提示找不到 python：同样装 Anaconda。
2. 打开 **Anaconda Prompt**（或 PowerShell），执行：

   ```
   pip install label-studio==1.23.0
   pip install pillow pandas numpy
   ```

   推荐装 1.23.0，这是测试过的版本。别的版本也能用：启动脚本、标注界面配置、本地存储、导入都是
   Label Studio 的标准功能；只有第 6 步的翻页脚本依赖页面内部结构，换版本后可能出不来按钮，
   但不影响正常标注。第二行是辅助脚本用的库，只标注不统计可以不装。
   安装命令一定带上 `==1.23.0`：Python 太老时它会直接报 `No matching distribution`，而不是悄悄装个老版本。
3. 验证：`python -m pip show label-studio`，`Version:` 一行是 1.23.0 即可。
   安装时如果出现黄色的 `WARNING: The script label-studio.exe is installed in '...\Scripts' which is not on PATH`，
   不用管，启动脚本会自动绕过（见第 9 节第一条）。

## 2. 配置并运行启动脚本

1. 用记事本打开 `start_label_studio.bat`，找到 `SETTINGS` 那一块，把 `DATA_ROOT` 改成你的数据根目录，例如：

   ```
   set DATA_ROOT=E:\codex_data
   ```

   注意填的是**包含 `00_artifacts` 的那一层**，不是 `DAPI_comb` 这类图片文件夹本身。
   启动后黑窗口第一行 `Local images root:` 显示的就是它，在它后面接上 `\00_artifacts\pooled_patches\DAPI_comb` 应该是一个真实存在的文件夹。

   `CONDA_ACTIVATE` 留空即可：Anaconda / Miniconda 装在默认位置会自动找到；如果 Label Studio 装在别的 conda 环境或别的路径，填那个环境的 `...\Scripts\activate.bat`。
2. 双击 `start_label_studio.bat`。第一次会初始化数据库，等几十秒。黑窗口里看到
   `Starting development server at http://0.0.0.0:8080/` 就好了，浏览器会自动打开 http://localhost:8080 。
3. **以后每次都用这个 .bat 启动。** 直接在终端敲 `label-studio` 会少两个环境变量，所有图片都会显示不出来；把变量写进 `.env` 也没用。
4. 关闭：在那个黑窗口按 `Ctrl+C`，再关窗口。标注结果都在数据库里，不会丢。

## 3. 注册账号

第一次打开页面点 **Sign Up**，填邮箱和密码。这是你电脑上的本地库，邮箱不会被发送到任何地方，但密码要记住。忘了可以在 Anaconda Prompt 里重置：

```
label-studio reset_password --username 你的邮箱 --password 新密码
```

## 4. 新建项目并导入图片（每批图片一个项目）

### 4.1 建项目、贴标注界面

1. 右上角 **Create** → Project Name 填一个名字，例如 `tile_qc_DAPI`。
2. 切到 **Labeling Setup** 标签 → 左下 **Custom template** → 点 **Code**（不是 Visual）。
3. 删掉原有内容，把 `label_config_simple.xml` 的全部内容粘进去。右侧预览出现图片位置和 9 个类别（clean … alignment_error）加一个 unsure 即正确。
4. 点 **Save**。这一步不要导入数据。

### 4.2 加本地文件存储（不做这一步，图片全部 404）

1. 进入项目 → 右上角 **Settings** → 左侧 **Cloud Storage** → **Add Source Storage**。
2. Storage Type 选 **Local files**。
3. **Absolute local path** 填这批图片的文件夹，盘符大写，例如：
   `E:\codex_data\00_artifacts\pooled_patches\DAPI`
   它必须在数据根目录下面，不能等于根目录本身。
4. Import Method 保持默认，File Name Filter 留空。
5. **Check Connection** 成功后点 **Add Storage**。
6. **不要点 Sync Storage。** 任务用下一步的 json 导入。

### 4.3 导入任务文件

回到任务列表（点左上角项目名）→ 右上角 **Import** → **Upload Files** → 选对应的 json → 右上角 **Import**。

| 批次 | 4.2 里填的存储路径 | 4.3 导入的文件 | 任务数 |
|---|---|---|---|
| 第一轮 | `<根目录>\00_artifacts\pooled_patches\DAPI` | `tasks_pooled_DAPI_raw.json` | 857 |
| 第二批 | `<根目录>\00_artifacts\pooled_patches\_round2_rare` | `tasks_round2_rare_raw.json` | 525 |
| 带分割轮廓 | `<根目录>\00_artifacts\pooled_patches\DAPI_comb` | `tasks_pooled_DAPI_comb.json` | 857 |

### 4.4 检查

随便点开一张，图片能显示就对了。显示坏图标时按顺序查：是不是用 .bat 启动的 → 4.2 的路径（大小写、是否正好是图片所在文件夹的上层）→ `DATA_ROOT` 是否正确。

标注前建议在任务列表表头的列设置里把 `src_folders`、`src_name` 两列隐藏：它们是模型的预测类别，看着会被带偏。

### 4.5 想扫自己的新文件夹

```
cd 这个文件夹
python make_tasks.py <图片文件夹> --root <数据根目录> --pattern "*__raw.png" -o tasks_xxx.json
```

同一张 tile 出现在多个子文件夹时只生成一条；路径里有 `+` 之类的字符会自动编码。

## 5. 快捷键：回车提交

默认是 `Ctrl+Enter` 提交。想改成回车：右上角头像 → **Account & Settings** → **Hotkeys**（标着 Beta）→ **Annotation Actions** 分组里找到 **Submit Annotation** → 点它的按键框，按一下回车，显示成 `enter` → 保存。这个设置跟着账号走，所有项目都生效。

标注界面里：数字键 `1`–`9` 对应 9 个类别，`0` 是 unsure，可以多选。

## 6. 浏览器翻页脚本（Tampermonkey）

有两个互相独立的脚本，可以只装第一个：
- **`ls_next_task.user.js`：翻页 / 回上一条 / 跳转**（只管界面，不改标注内容）：从任务列表点开一张图后，Update / Submit 旁边多出 **‹ 上一张 / 下一张 › / ↩ 上一条** 三个按钮和一个跳转框。快捷键都和 Alt 一起按：`Alt+↓` / `Alt+↑` 下一张 / 上一张；`Alt+←` 回到刚才离开的那条（在列表里点来点去也算）、`Alt+→` 再往前；`Alt+G` 光标进跳转框，填"第几张"回车跳过去，编号和旁边显示的"第 n / 共 m"是同一套。翻页前有改动会自动保存。只在"点开单张图"的模式下起作用，**Label All Tasks** 模式照常用回车。
- **`ls_auto_usable.user.js`：自动勾 usable / un-usable**（可选；两种模式都有效）：改动 category 后，选了 clean 就自动勾 usable，选了别的就勾 un-usable，一个都没选就两个都去掉；unsure 不受影响。只在你改动 category 之后才动，打开一张图时不会改它已有的勾选。配置里没有 usable / un-usable 的项目自动跳过。

### 6.1 装扩展

Chrome 打开 [Chrome 网上应用店](https://chromewebstore.google.com/) 搜 **Tampermonkey**，Edge 打开 Edge 外接程序商店搜同名，点"添加"。

### 6.2 允许运行用户脚本（新版浏览器必做，否则脚本装了也不跑）

- **Chrome**：地址栏打开 `chrome://extensions` → Tampermonkey 的 **详细信息** → 打开 **允许用户脚本**（Allow User Scripts）。旧版 Chrome 没有这一项的话，打开右上角 **开发者模式**。
- **Edge**：地址栏打开 `edge://extensions` → 篡改猴（Tampermonkey）的 **详细信息** → 打开 **允许用户脚本**。
  旧版 Edge 没有这一项的话，打开 `edge://extensions` 左下角的 **开发人员模式**。
- 两个浏览器都要在同一个"详细信息"页里把 **网站访问权限**（Site access）设成 **在所有网站上**（On all sites）。

判断方法：在 Label Studio 页面点 Tampermonkey 图标——
- 弹窗顶部有"请启用'允许用户脚本'扩展设置" / "Please enable the Allow User Scripts…"：允许用户脚本没开；
- 弹窗里有"篡改猴没有访问此页面的权限"：网站访问权限没设成"在所有网站上"。

做完以后在 Label Studio 页面按 `Ctrl+F5`，还不行就重启一次浏览器。另外浏览器地址要用 `http://localhost:8080`，
不要照着启动窗口输 `http://0.0.0.0:8080`，脚本不认这个地址。

### 6.3 装脚本

1. 点 Tampermonkey 图标 → **管理面板**（Dashboard）→ 左上角 **+**（新建脚本）。
2. 编辑框里的模板全选删掉，用记事本打开 `ls_next_task.user.js`，全选复制，粘进编辑框。
3. `Ctrl+S` 保存。管理面板列表里出现 "Label Studio 标注界面：翻页 / 回上一条 / 跳转"，开关是绿色的。
4. 要自动勾 usable 的话，用同样的步骤把 `ls_auto_usable.user.js` 再装一个（新建脚本，不要贴进上面那个里）。
   项目里已经预填好 usable / un-usable、不想被改写时，就别装它。

### 6.4 验证

刷新 Label Studio 页面（`Ctrl+F5`）。右下角弹出 **"翻页脚本 v1.8 已启用"** 即成功（装了自动勾选脚本的话，约 2 秒后再弹一条"自动勾 usable 脚本 v1.0 已启用"）。没弹的话按 `F12` → Console，输入 `window.__lsNavInstalled` 回车：返回 `'1.8'` 是脚本在、只是提示被挡住；返回 `undefined` 回到 6.2 检查。

### 6.5 地址不是 localhost:8080

脚本只在 `http://localhost:8080` 和 `http://127.0.0.1:8080` 上运行。端口不同，或者是连别人电脑上的服务，在管理面板里打开脚本，把开头两行 `@match` 改成实际地址，例如 `http://192.168.1.20:8080/*`，保存。

### 6.6 扩展装不上时的备用办法：控制台粘贴

不装任何扩展也能用：在 Label Studio 页面按 `F12` → **Console**（控制台）→ 把 `ls_next_task.user.js` 的全部内容粘进去 → 回车，
右下角出现"已启用"即可。第一次粘贴时浏览器会警告，按提示先输入 `allow pasting` 回车，再粘贴一次。
缺点是刷新页面后失效，要重新粘贴；在页面里切任务、切项目不会失效。

## 7. 日常流程

1. 双击 `start_label_studio.bat`。
2. 项目页面 **Label All Tasks** 一张张标；数字键选类别，回车提交。中途退出，下次点进来接着标。
3. 想回头改：任务列表里点那条任务 → 改 → `Alt+Enter` 更新；或者用 6 里的翻页脚本逐张过。
4. 导出：项目页面 **Export** → 选 **JSON** → 下载。
5. 更多操作（多人标注、复查、统计）见 `README.md`。

## 8. 另一种做法：不装，直接连别人的服务

两台电脑在同一局域网时，可以不装 Label Studio，浏览器直接打开 `http://<对方电脑的IP>:8080` 注册账号标注，图片由对方电脑提供。只需做第 5、6 步，脚本的 `@match` 按 6.5 改成对方地址。对方那边要让 Windows 防火墙放行 8080 端口（第一次启动时弹出的"允许访问"对话框点允许即可）。

## 9. 常见问题

- **`'label-studio' 不是内部或外部命令`，但 pip 显示已经装好了**：pip 没权限写 Python 的安装目录时，会装到
  `C:\Users\<你>\AppData\Roaming\Python\PythonXX\` 下，而那里的 `Scripts` 文件夹默认不在 PATH 上，所以命令找不到。
  双击 `start_label_studio.bat` 即可，它找不到命令时会自动改用 `python -m label_studio.server start` 启动；
  手动启动也可以直接敲这一句。如果 pip 输出里的路径带 `Python37`、`Python38`、`Python39`，说明 Python 太老，回到第 1 步装 Anaconda。
- **pip 安装时报 `Preparing metadata (pyproject.toml) ... error`，日志里有 `mesonpy`、`ninja`、`cl /?`、`gcc --version`**：
  pip 没找到 numpy 等包的现成安装包，正在拿源码编译，而电脑上没有编译器。几乎都是 Python 版本太新或太老造成的，
  不要去装编译器，按第 1 步装 Anaconda、在 Anaconda Prompt 里重新 `pip install label-studio==1.23.0`。
  如果 `python -m pip config list` 显示配了国内镜像，安装命令后面加 `-i https://pypi.org/simple` 再试。
- **启动时报 `FileExistsError: [WinError 183] 当文件已存在时，无法创建该文件 ...\label-studio\label-studio\media`**：
  那个位置有一个叫 `media` 的东西但不是文件夹（多半是以前装的老版本留下的）。还没标过东西的话，把
  `%LOCALAPPDATA%\label-studio` 整个改名为 `label-studio_old` 再启动，重新注册即可；标过东西就只把那个 `media` 改名为 `media_old`。
- **装好了，但页面和这里写的对不上（没有 Hotkeys 设置、存储设置界面不一样）**：装成了老版本。
  `python -m pip show label-studio` 看 Version，不是 1.23.0 就按第 1 步重新装。
- **图片全部显示不出来**：十有八九是没用 .bat 启动。先 `Ctrl+C` 关掉，双击 .bat 重开，浏览器 `Ctrl+F5`。还不行查 4.2 的路径。
- **个别图片 404**：这个文件夹里的三个 json 已经处理过特殊字符；自己用旧版 `make_tasks.py` 生成的 json 请重新生成。
- **Edge 外接程序商店里 Tampermonkey 显示"不兼容 / Incompatible"**：商店按浏览器版本判断，Edge 太旧就会这样。
  地址栏打开 `edge://settings/help`，让它更新到最新并重启后再装。Windows 7 / 8.1 上的 Edge 停在 109 版、无法再更新，
  这种情况用 6.6 的控制台粘贴办法。另外确认是在 Edge 本身里打开商店，而不是在 Chrome、360、QQ 等其它浏览器里。
- **Tampermonkey 图标有脚本、但按 Alt 没反应**：6.2 的开关没开，或者脚本列表里它的开关是灰的。开了以后刷新页面。
- **Submit 按钮灰色按不动**：category 一个都没选，至少要选一个。
- **配置保存时报 "annotation(s) created with tag …"**：有标注或草稿在用某个类别，不能删它。只加类别不会报错。
