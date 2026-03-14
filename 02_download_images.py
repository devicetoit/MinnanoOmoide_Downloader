import os
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from tqdm import tqdm

DOWNLOAD_DIR = "downloaded_images"
IMAGE_LIST_PATH = "image_lists.txt"
MAX_WORKERS = 10
REQUEST_TIMEOUT = (10, 30)
CHUNK_SIZE = 8192


def download_image(url, index, output_dir):
    """単一の画像をダウンロードする。"""
    try:
        with requests.get(url, stream=True, timeout=REQUEST_TIMEOUT) as response:
            response.raise_for_status()
            save_response_content(response, build_image_path(output_dir, index))
        return None
    except requests.exceptions.RequestException as error:
        return f"URL {url} のダウンロード中にエラー: {error}"


def build_image_path(output_dir, index):
    """画像ファイルの保存先を返す。"""
    return os.path.join(output_dir, f"image_{index:04d}.jpg")


def save_response_content(response, file_path):
    """レスポンス内容をファイルへ保存する。"""
    with open(file_path, "wb") as image_file:
        for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
            if chunk:
                image_file.write(chunk)


def download_images_parallel(file_path=IMAGE_LIST_PATH):
    """画像リンクをファイルから読み込み、並列で画像をダウンロードする。"""
    ensure_download_directory_exists(DOWNLOAD_DIR)
    print(f"画像は '{DOWNLOAD_DIR}' フォルダに保存されます。")

    urls = load_image_urls(file_path)
    if urls is None or not urls:
        return

    error_count = download_all_images(urls, DOWNLOAD_DIR)

    print("\nダウンロード処理が完了しました。")
    if error_count > 0:
        print(f"{error_count}件のエラーが発生しました。詳細は上記のログを確認してください。")


def ensure_download_directory_exists(output_dir):
    """保存先ディレクトリを作成する。"""
    os.makedirs(output_dir, exist_ok=True)


def load_image_urls(file_path):
    """画像 URL 一覧をファイルから読み込む。"""
    try:
        with open(file_path, "r", encoding="utf-8") as file:
            urls = [line.strip() for line in file if line.strip()]
    except FileNotFoundError:
        print(f"エラー: {file_path} が見つかりません。")
        print("先に 01_get_image_lists.py を実行して、画像リストを作成してください。")
        return None

    if not urls:
        print("画像リストが空です。ダウンロードするものがありません。")
        return None

    return urls


def download_all_images(urls, output_dir):
    """URL 一覧を並列ダウンロードし、エラー件数を返す。"""
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(download_image, url, index, output_dir)
            for index, url in enumerate(urls)
        ]

        error_count = 0
        progress = tqdm(as_completed(futures), total=len(urls), desc="画像をダウンロード中")
        for future in progress:
            error_message = future.result()
            if error_message:
                progress.write(error_message)
                error_count += 1

    return error_count


if __name__ == "__main__":
    download_images_parallel()
