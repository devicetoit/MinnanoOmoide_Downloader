import os
import re
import time
import configparser
from contextlib import contextmanager
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import NoSuchElementException, TimeoutException

# --- 設定の読み込み ---
config = configparser.ConfigParser()
config.read('config.ini', encoding='utf-8')

# ログイン情報
ID = os.getenv("LOGIN_ID")
PASS = os.getenv("LOGIN_PASS")

url_login = "https://ps.happysmile-inc.jp/sys/UserLogin"
url_room = config.get('settings', 'url_room')
parent_category = config.get('settings', 'parent_category', fallback='')
text_album = config.get('settings', 'text_album')
album_match_mode = config.get('settings', 'album_match_mode', fallback='strict')
# --- 設定ここまで ---

@contextmanager
def managed_browser():
    """ブラウザの起動と終了を管理するコンテキストマネージャ"""
    browser = webdriver.Chrome()
    browser.implicitly_wait(10)
    try:
        yield browser
    finally:
        print("ブラウザを閉じています...")
        browser.quit()

def main():
    """メイン処理"""
    with managed_browser() as browser:
        try:
            login_to_site(browser)
            navigate_to_album(browser)
            output_links = collect_image_links(browser)
            save_links_to_file(output_links)
            print("\n画像リストの取得が完了しました。")
        except Exception as e:
            print(f"処理中にエラーが発生しました: {e}")

def login_to_site(browser):
    """サイトにログインする"""
    print("ログインしています...")
    browser.get(url_login)
    browser.find_element(By.NAME, "data[mail]").send_keys(ID)
    browser.find_element(By.NAME, "data[password]").send_keys(PASS)
    browser.find_element(By.NAME, "mode_login").click()
    print("ログインしました。")

def navigate_to_album(browser):
    """アルバムページに移動する"""
    print(f"アルバム「{text_album}」に移動しています...")
    browser.get(url_room)
    print(f"test...")
    WebDriverWait(browser, 100).until(
        EC.presence_of_element_located((By.ID, "categoryBtn"))
    ).click()
    print(f"test2...")
    if parent_category:
        print(f"サブフォルダ「{parent_category}」に移動しています...")
        WebDriverWait(browser, 100).until(
            EC.presence_of_element_located((By.LINK_TEXT, parent_category))
        ).click()
        time.sleep(1) # 展開アニメーションや読み込みのための待機
    else:
        print("サブフォルダの指定がないため、スキップします。")
    # 「アルバム名(数字)」という形式に正確にマッチするものを探す
    if album_match_mode == 'exact':
        print(f"完全一致モードでアルバムを照合中: {text_album}")
        pattern = rf"^{re.escape(text_album)}$"
        xpath_candidates = f"//a[text()='{text_album}']"
    else:
        print(f"厳密マッチモード(strict)でアルバムを照合中: ^{re.escape(text_album)}\\(\\d+\\)$")
        pattern = rf"^{re.escape(text_album)}\(\d+\)$"
        xpath_candidates = f"//a[starts-with(text(), '{text_album}')]"
    
    # アルバム名で始まるまたは一致するリンク要素をすべて取得
    # visibility_of_all_elements_located を使用して、画面上に表示されているものだけを対象にする
    try:
        elements = WebDriverWait(browser, 10).until(
            EC.visibility_of_all_elements_located((By.XPATH, xpath_candidates))
        )
    except TimeoutException:
        # 可視状態の要素が見つからない場合、念のため存在だけ確認してログを出す
        print("警告: 可視状態の候補が見つかりませんでした。すべての要素から検索します。")
        elements = browser.find_elements(By.XPATH, xpath_candidates)
    
    print(f"検索された候補数: {len(elements)}")
    for el in elements:
        print(f"  - 候補テキスト: '{el.text}'")

    target_element = None
    for el in elements:
        if re.fullmatch(pattern, el.text):
            target_element = el
            break
            
    if target_element:
        print(f"マッチ成功: '{target_element.text}' をクリックします。")
        # スクロールして要素を中央に持ってくる（念のため）
        browser.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_element)
        time.sleep(0.5)
        target_element.click()
    else:
        mode_desc = "完全一致" if album_match_mode == 'exact' else "アルバム名(数字)"
        # ページ内の全リンクをログ出力してデバッグを助ける
        all_links = browser.find_elements(By.TAG_NAME, "a")
        print(f"デバッグ: ページ内の全リンク数: {len(all_links)}")
        raise Exception(f"アルバム「{text_album}」が見つかりませんでした（モード: {mode_desc}）。正規表現: {pattern}")
    print("アルバムに移動しました。")

def collect_image_links(browser):
    """画像リンクを収集する"""
    output_links = []
    for _ in range(99):
        output_links += get_url(browser)
        if not go_to_next_page(browser):
            break
    return output_links

def go_to_next_page(browser):
    """次のページに移動する"""
    try:
        next_link = browser.find_element(By.CSS_SELECTOR, 'a[rel="next"]')
        browser.get(next_link.get_attribute("href"))
        return True
    except NoSuchElementException:
        print("次のページはありません")
        return False

def get_url(browser):
    """現在のページから画像リンクを取得する"""
    photo_list_inner = browser.find_element(By.ID, "photoListInner")
    photo_boxes = photo_list_inner.find_elements(By.CSS_SELECTOR, "div.photoBox")

    image_links = []
    for photo_box in photo_boxes:
        modal_opened = False
        try:
            first_div = photo_box.find_element(By.CSS_SELECTOR, "div.inner > div")
            first_div.click()
            modal_opened = True
            WebDriverWait(browser, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "#imageWrap > img"))
            )
            image_src = browser.find_element(By.CSS_SELECTOR, "#imageWrap > img").get_attribute("src")
            image_links.append(image_src + "\n")
        except (NoSuchElementException, TimeoutException) as e:
            print(f"画像リンクの取得に失敗しました: {e}")
        finally:
            if modal_opened:
                close_image_modal_safely(browser)
    return image_links

def close_image_modal(browser):
    """画像モーダルを閉じる"""
    WebDriverWait(browser, 10).until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "#modalHeader > span.close"))
    ).click()
    WebDriverWait(browser, 10).until(
        EC.invisibility_of_element_located((By.CSS_SELECTOR, "#modalHeader > span.close"))
    )

def close_image_modal_safely(browser):
    """開いている画像モーダルがあれば閉じる"""
    try:
        close_image_modal(browser)
    except TimeoutException:
        print("警告: 画像モーダルを閉じられませんでした。次の処理を継続します。")

def save_links_to_file(links):
    """リンクをファイルに追記する"""
    with open("./image_lists.txt", "a") as file:
        file.writelines(links)

if __name__ == "__main__":
    main()
