# -*- coding: utf-8 -*-
"""
【注意】このスクリプトは現在開発中です。
透かし文字の除去はまだ不完全であり、期待通りに動作しない可能性があります。
"""

import cv2
import numpy as np
import os
from tqdm import tqdm

# --- 設定 ---
# 入力元フォルダ（ダウンロードした画像がある場所）
INPUT_DIR = "downloaded_images"
# 出力先フォルダ（透かし文字を除去した画像を保存する場所）
OUTPUT_DIR = "watermark_removed"
# --- 設定ここまで ---

def remove_watermark(image_path, output_path):
    """画像から透かし文字を除去して保存する（中央集中型）"""
    try:
        # 画像を読み込む
        img = cv2.imread(image_path)
        if img is None:
            return f"画像が読み込めませんでした: {image_path}"

        # --- 処理範囲を画像中央に限定 ---
        h, w, _ = img.shape
        # 画像の中央、高さ40%・幅80%の領域を処理対象とする (この範囲は調整可能)
        y_start, y_end = int(h * 0.3), int(h * 0.7)
        x_start, x_end = int(w * 0.1), int(w * 0.9)
        roi = img[y_start:y_end, x_start:x_end]

        # ROI（注目領域）をHSV色空間に変換
        hsv_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)

        # --- 透かし文字のマスクをより厳密に作成 ---
        # 半透明の白を想定し、明度が高く、彩度が非常に低い領域をターゲットにする
        lower_white = np.array([0, 0, 190])
        upper_white = np.array([180, 30, 255])
        mask_roi = cv2.inRange(hsv_roi, lower_white, upper_white)

        # マスクを膨張させ、文字の輪郭を確実に捉える
        kernel = np.ones((3,3), np.uint8)
        dilated_mask_roi = cv2.dilate(mask_roi, kernel, iterations=2)

        # 元の画像と同じサイズの黒いマスクを作成し、中央部分にROIのマスクをはめ込む
        final_mask = np.zeros(img.shape[:2], np.uint8)
        final_mask[y_start:y_end, x_start:x_end] = dilated_mask_roi

        # インペインティング（画像修復）を実行
        restored_img = cv2.inpaint(img, final_mask, 3, cv2.INPAINT_NS)

        # 処理後の画像を保存
        cv2.imwrite(output_path, restored_img)
        return None # 成功

    except Exception as e:
        return f"エラーが発生しました ({os.path.basename(image_path)}): {e}"

def main():
    """メイン処理"""
    # 入力フォルダの存在チェック
    if not os.path.isdir(INPUT_DIR):
        print(f"エラー: 入力フォルダ '{INPUT_DIR}' が見つかりません。")
        print("先に 02_download_images.py を実行して画像をダウンロードしてください。")
        return

    # 出力フォルダを作成
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    print(f"処理後の画像は '{OUTPUT_DIR}' フォルダに保存されます。")

    # 処理対象の画像ファイルを取得
    image_files = [f for f in os.listdir(INPUT_DIR) if f.lower().endswith(('.jpg', '.jpeg', '.png'))]

    if not image_files:
        print(f"'{INPUT_DIR}' フォルダに処理対象の画像がありません。")
        return

    # tqdmで進捗バーを表示しながら処理
    progress = tqdm(image_files, desc="透かし文字を除去中")
    error_count = 0
    for filename in progress:
        input_path = os.path.join(INPUT_DIR, filename)
        output_path = os.path.join(OUTPUT_DIR, filename)
        
        result = remove_watermark(input_path, output_path)
        if result:
            progress.write(result)
            error_count += 1

    print("\n処理が完了しました。")
    if error_count > 0:
        print(f"{error_count}件のエラーが発生しました。詳細は上記のログを確認してください。")

if __name__ == "__main__":
    main()
