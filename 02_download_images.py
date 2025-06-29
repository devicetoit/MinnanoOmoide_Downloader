import os
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

# --- 設定 ---
# 画像を保存するフォルダ名
DOWNLOAD_DIR = "downloaded_images"
# 並列ダウンロード数
MAX_WORKERS = 10
# --- 設定ここまで ---

def download_image(url, index, dir_path):
    """単一の画像をダウンロードする"""
    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()

        # ファイル名を image_xxxx.jpg 形式に統一
        image_filename = os.path.join(dir_path, f"image_{index:04d}.jpg")

        with open(image_filename, "wb") as img_file:
            for chunk in response.iter_content(chunk_size=8192):
                img_file.write(chunk)
        return None # 成功時はNoneを返す
    except requests.exceptions.RequestException as e:
        return f"URL {url} のダウンロード中にエラー: {e}" # 失敗時はエラーメッセージを返す

def download_images_parallel(file_path="image_lists.txt"):
    """画像リンクをファイルから読み込み、並列で画像をダウンロードする"""
    # 保存先ディレクトリを作成
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    print(f"画像は '{DOWNLOAD_DIR}' フォルダに保存されます。")

    # URLリストを読み込み
    try:
        with open(file_path, "r") as file:
            urls = [line.strip() for line in file if line.strip()]
    except FileNotFoundError:
        print(f"エラー: {file_path} が見つかりません。")
        print("先に 01_get_image_lists.py を実行して、画像リストを作成してください。")
        return

    if not urls:
        print("画像リストが空です。ダウンロードするものがありません。")
        return

    # ThreadPoolExecutorを使って並列ダウンロード
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        # futureとURLの対応を保持
        future_to_url = {executor.submit(download_image, url, index, DOWNLOAD_DIR): url for index, url in enumerate(urls)}
        
        # tqdmで進捗バーを表示
        progress = tqdm(as_completed(future_to_url), total=len(urls), desc="画像をダウンロード中")
        
        error_count = 0
        for future in progress:
            result = future.result()
            if result:
                # エラーメッセージをプログレスバーの隣に表示
                progress.write(result)
                error_count += 1

    print("\nダウンロード処理が完了しました。")
    if error_count > 0:
        print(f"{error_count}件のエラーが発生しました。詳細は上記のログを確認してください。")

if __name__ == "__main__":
    download_images_parallel()
