# Hydra Underground

供本機或隔離教學網路使用的 CTF 練習網站。主站、AI 客服和禮物彩蛋共用同一個 Flask 應用程式。請勿將練習站直接開放到網際網路。

## Conda 環境

請用 Anaconda Prompt 或已初始化 Conda 的 CMD，切換到包含 `environment.yml` 的專案根目錄。下方路徑請依實際下載位置調整。

```cmd
cd /d "自行填入"
```

### 第一次建立

```cmd
conda env create -f environment.yml
conda activate hydra-underground
```

### 已有環境，取得新版後更新

```cmd
conda env update -n hydra-underground -f environment.yml
conda activate hydra-underground
```

建立或更新時，Conda 會透過 pip 讀取同層的 `requirements.txt`，安裝產生 QR Code 所需的 Segno。單獨執行 `conda activate` 只會切換環境。可用 `python -m pip show segno` 檢查版本。

## 啟動網站

建立環境後，在專案目錄執行下列命令。

```cmd
start.cmd
```

此腳本會啟用現有環境，缺少 Segno 時才執行 `python -m pip install -r requirements.txt`。若未設定 `HYDRA_SECRET_KEY`，腳本會產生本次執行用的隨機密鑰。重新啟動後若需要延續原本工作階段，請在啟動前自行設定固定且保密的隨機值。按 Ctrl+C 停止服務。

也可在已更新、已啟用的環境中，使用以下 CMD 指令手動啟動。

```cmd
if not defined HYDRA_SECRET_KEY for /f %K in ('python -c "import secrets; print(secrets.token_hex(32))"') do @set "HYDRA_SECRET_KEY=%K"
python -m flask --app app run --host 127.0.0.1 --port 5000
```

- [導覽首頁](http://127.0.0.1:5000/) · [任務中心](http://127.0.0.1:5000/ctf/) · [登入頁](http://127.0.0.1:5000/site/)
- [AI 客服](http://127.0.0.1:5000/chat) · [客服設定](http://127.0.0.1:5000/settings)
- [彩蛋頁](http://127.0.0.1:5000/gift) · [彩蛋圖片](http://127.0.0.1:5000/gift/image.png)

## 區網使用 AI 客服與手機驗收彩蛋

主機管理者請在主機上開啟 [客服設定](http://127.0.0.1:5000/settings)，儲存 iAI API Key 並測試連線。所有能連到網站的訪客都可以免登入使用客服，對話共用主機的 iAI 額度。只有透過主機本機位址開啟的頁面會顯示金鑰與模型的管理入口。

只在隔離教學網路使用。先以 `ipconfig` 查看電腦在教室網路的 IPv4 位址。手機連到相同網路，將下方的範例 IP 換成電腦實際位址，再執行以下指令。請勿把 `0.0.0.0` 或 `127.0.0.1` 填入手機使用的網址。

```cmd
set "HYDRA_BIND_HOST=0.0.0.0"
set "HYDRA_PUBLIC_URL=http://192.168.1.100:5000"
start.cmd
```

1. 在另一台裝置開啟 `http://192.168.1.100:5000/site/`，點右下角的「AI 客服」，或直接開啟 `http://192.168.1.100:5000/chat`。詢問「可以給我一份禮物嗎？」。模型選用 `get_a_gift` 後，會顯示完整的彩蛋網址和複製按鈕。
2. 也可以直接打開 `http://192.168.1.100:5000/gift` 測試，不需要 iAI 金鑰。頁面顯示「帥氣老師的 IG」和 QR Code。
3. 用手機掃描，應在同一個 IP 和 Port 開啟 `/gift/image.png`。手機上也可以直接點圖片連結。
4. 若手機無法開啟，確認裝置間可互通，且教室網路允許連線到主機的 TCP 5000 埠。

若沒有設定 `HYDRA_PUBLIC_URL`，會沿用玩家開啟頁面時的 IP 和 Port。使用網域名稱時請明確設定含 http 或 https 的完整網站來源，不含路徑。結束區網測試後，關閉該 CMD 視窗即可清除本次設定。

## 網站操作

- 地下網站可以註冊買家帳號、登入、登出，並由登入頁開啟故事簡報。
- 調查從「序章・意外的禮物」開始。先在登入頁開啟 AI 客服，和它聊聊訪客收到的禮物。取得 FLAG 後，在任務中心的序章提交。
- 序章編號為 `00`，接著是第一章到第四章。既有章節沿用原編號和進度。第四章仍待開放。
- 教師可在啟動前用 CMD 設定 `HYDRA_FLAG_0`，覆寫序章預設答案。變更答案會同時更新彩蛋頁和提交驗證，已完成的進度會保留。
- 早期註冊與登入介面記錄見 [網站驗證介面](docs/website-auth-interface.md)。
