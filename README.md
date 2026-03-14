# Image Link Collector and Downloader

このプロジェクトは、指定されたウェブサイトにログインし、特定のアルバムページから画像リンクを収集し、その画像をダウンロードするためのスクリプトを提供します。

## 必要条件

- Python 3.x
- Selenium
- ChromeDriver
- requests
- tqdm
- ログイン情報を `config.ini` の `[auth]` に記載するか、環境変数 `LOGIN_ID` / `LOGIN_PASS` を設定
- `url_room`を展示室のurlに書き換える
- 必要なら `parent_category` に親フォルダ名を指定
- `text_album`をアルバム名に書き換える
- 必要に応じて `album_match_mode` を `exact` または `strict` に設定

## インストール

1. 必要なPythonパッケージをインストールします。

   ```bash
   pip install -r requirements.txt
   ```

2. [ChromeDriver](https://sites.google.com/chromium.org/driver/) をダウンロードし、システムのPATHに追加します。

## 認証情報の設定

認証情報は、Git 共有されない `config.ini` に書く方法を推奨します。`config.ini` は `.gitignore` に含まれているため、コミットされません。

例:

```ini
[auth]
login_id = your_email@example.com
login_pass = your_password

[settings]
url_room = https://ps.happysmile-inc.jp/sys/UserRoom/index/XXXXXX
parent_category = 発表会
text_album = アルバム名
album_match_mode = exact
```

環境変数でも設定できます。`config.ini` に値がある場合はそちらを優先します。

- `LOGIN_ID`: ログインに使用するメールアドレス
- `LOGIN_PASS`: ログインに使用するパスワード

例（Linux/Mac）:

```bash
export LOGIN_ID="your_email@example.com"
export LOGIN_PASS="your_password"
```

例（Windows）:

```cmd
set LOGIN_ID=your_email@example.com
set LOGIN_PASS=your_password
```

## 使用方法

`config.ini` の主な設定値:

- `url_room`: 展示室ページの URL
- `parent_category`: 親フォルダを開く必要がある場合だけ指定
- `text_album`: 開きたいアルバム名
- `album_match_mode = exact`: アルバム名に完全一致するリンクを探す
- `album_match_mode = strict`: `アルバム名(数字)` の形式に一致するリンクを探す

1. 画像リンクを収集するために、`01_get_image_lists.py` を実行します。

   ```bash
   python 01_get_image_lists.py
   ```

   - スクリプトが完了すると、`image_lists.txt` ファイルが上書き更新され、重複を除いた画像リンクが保存されます。

2. 収集したリンクから画像をダウンロードするために、`02_download_images.py` を実行します。

   ```bash
   python 02_download_images.py
   ```

   - 各画像は `image_0.jpg`, `image_1.jpg`, ... のように保存されます。

## 注意事項

- スクリプトは、指定されたアルバムページから最大99ページ分の画像リンクを収集します。
- ウェブサイトの構造が変更された場合、スクリプトが正常に動作しない可能性があります。その場合は、セレクタやURLを更新してください。

## ライセンス

このプロジェクトはMITライセンスの下で公開されています。
