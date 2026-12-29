import argparse
import glob
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from requests.adapters import HTTPAdapter
from tqdm import tqdm
from urllib3.util.retry import Retry

DOWNLOAD_DIR = "downloaded_images"
IMAGE_LIST_PATH = "image_lists.txt"
MAX_WORKERS = 10
REQUEST_TIMEOUT = (10, 30)
CHUNK_SIZE = 8192
# 一時的な失敗（接続エラー、429、5xx）は、間隔を広げながら最大3回までやり直す
RETRY_TOTAL = 3
RETRY_BACKOFF = 1.0
RETRY_STATUSES = (429, 500, 502, 503, 504)
PARTIAL_SUFFIX = ".part"
DEFAULT_EXTENSION = ".jpg"

CONTENT_TYPE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/pjpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/bmp": ".bmp",
}

_thread_local = threading.local()


def build_session():
    """再試行の設定をした requests.Session を作る。"""
    retry = Retry(
        total=RETRY_TOTAL,
        connect=RETRY_TOTAL,
        read=RETRY_TOTAL,
        status=RETRY_TOTAL,
        backoff_factor=RETRY_BACKOFF,
        status_forcelist=RETRY_STATUSES,
        allowed_methods=frozenset(["GET"]),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def get_session():
    """スレッドごとに1つの Session を使い回す（Session はスレッド間で共有しない）。"""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = build_session()
        _thread_local.session = session
    return session


def detect_extension(content_type, first_bytes):
    """Content-Type と先頭のバイト列から拡張子を決める。判別できなければ .jpg。"""
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in CONTENT_TYPE_EXTENSIONS:
        return CONTENT_TYPE_EXTENSIONS[mime]

    head = first_bytes or b""
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    if head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1"):
        return ".heic"
    return DEFAULT_EXTENSION


def build_image_stem(output_dir, index):
    """拡張子を除いた保存先のパスを返す。"""
    return os.path.join(output_dir, f"image_{index:04d}")


def find_existing_image(output_dir, index):
    """同じ番号の画像がすでに保存されていれば、そのパスを返す（途中のファイルは除く）。"""
    stem = build_image_stem(output_dir, index)
    for path in sorted(glob.glob(glob.escape(stem) + ".*")):
        if not path.endswith(PARTIAL_SUFFIX):
            return path
    return None


def download_image(url, index, output_dir, overwrite=False):
    """単一の画像をダウンロードする。戻り値は (状態, メッセージ)。状態は saved / skipped / error。"""
    if not overwrite and find_existing_image(output_dir, index):
        return "skipped", None

    try:
        with get_session().get(url, stream=True, timeout=REQUEST_TIMEOUT) as response:
            response.raise_for_status()
            save_response_content(response, build_image_stem(output_dir, index), overwrite)
        return "saved", None
    except (requests.exceptions.RequestException, OSError) as error:
        return "error", f"URL {url} のダウンロード中にエラー: {error}"


def save_response_content(response, stem, overwrite=False):
    """レスポンス内容を一時ファイルに書き、最後まで受け取れたら正式な名前に変える。"""
    partial_path = stem + PARTIAL_SUFFIX
    first_chunk = b""
    try:
        with open(partial_path, "wb") as image_file:
            for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                if not chunk:
                    continue
                if not first_chunk:
                    first_chunk = chunk
                image_file.write(chunk)
        final_path = stem + detect_extension(response.headers.get("Content-Type"), first_chunk)
        if overwrite:
            remove_other_extensions(stem, final_path)
        os.replace(partial_path, final_path)
        return final_path
    except BaseException:
        # 途中で失敗したファイルは残さない（次回の実行でやり直す）
        if os.path.exists(partial_path):
            os.remove(partial_path)
        raise


def remove_other_extensions(stem, keep_path):
    """上書き時、同じ番号で拡張子だけ違う古いファイルを消す。"""
    for path in glob.glob(glob.escape(stem) + ".*"):
        if path != keep_path and not path.endswith(PARTIAL_SUFFIX):
            os.remove(path)


def download_images_parallel(file_path=IMAGE_LIST_PATH, output_dir=DOWNLOAD_DIR, overwrite=False):
    """画像リンクをファイルから読み込み、並列で画像をダウンロードする。"""
    ensure_download_directory_exists(output_dir)
    print(f"画像は '{output_dir}' フォルダに保存されます。")

    urls = load_image_urls(file_path)
    if urls is None or not urls:
        return

    counts = download_all_images(urls, output_dir, overwrite)

    print("\nダウンロード処理が完了しました。")
    print(f"保存: {counts['saved']}件、保存済みのためスキップ: {counts['skipped']}件")
    if counts["error"] > 0:
        print(
            f"{counts['error']}件のエラーが発生しました。詳細は上記のログを確認してください。"
            "もう一度実行すると、失敗した画像だけを取り直します。"
        )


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


def download_all_images(urls, output_dir, overwrite=False):
    """URL 一覧を並列ダウンロードし、状態ごとの件数を返す。"""
    counts = {"saved": 0, "skipped": 0, "error": 0}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [
            executor.submit(download_image, url, index, output_dir, overwrite)
            for index, url in enumerate(urls)
        ]

        progress = tqdm(as_completed(futures), total=len(urls), desc="画像をダウンロード中")
        for future in progress:
            status, error_message = future.result()
            counts[status] += 1
            if error_message:
                progress.write(error_message)

    return counts


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="image_lists.txt の画像をまとめてダウンロードします。")
    parser.add_argument("--list", default=IMAGE_LIST_PATH, help="画像URL一覧のファイル（既定: image_lists.txt）")
    parser.add_argument("--out", default=DOWNLOAD_DIR, help="保存先フォルダ（既定: downloaded_images）")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="保存済みの画像も取り直して上書きする（既定では保存済みの番号はスキップ）",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    download_images_parallel(args.list, args.out, args.overwrite)
