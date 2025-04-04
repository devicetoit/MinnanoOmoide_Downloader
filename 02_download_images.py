import requests

def download_images(file_path="image_lists.txt"):
    """画像リンクをファイルから読み込み、画像をダウンロードする"""
    with open(file_path, "r") as file:
        for index, url in enumerate(file):
            url = url.strip()  # URLの前後の空白を削除
            try:
                response = requests.get(url)
                response.raise_for_status()  # HTTPエラーが発生した場合は例外を発生させる

                # 画像をjpgとして保存
                image_filename = f"image_{index}.jpg"
                with open(image_filename, "wb") as img_file:
                    img_file.write(response.content)
                print(f"{image_filename} を保存しました。")
            except requests.exceptions.RequestException as e:
                print(f"URL {url} の取得中にエラーが発生しました: {e}")

if __name__ == "__main__":
    download_images()