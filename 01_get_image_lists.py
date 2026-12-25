import configparser
import os
import re
import sys
import time
from contextlib import contextmanager

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

CONFIG_PATH = "config.ini"
OUTPUT_FILE_PATH = "image_lists.txt"
LOGIN_URL = "https://ps.happysmile-inc.jp/sys/UserLogin"
DEFAULT_ALBUM_MATCH_MODE = "strict"
MAX_PAGE_COUNT = 99
SHORT_WAIT_SECONDS = 10
LONG_WAIT_SECONDS = 100
ANIMATION_WAIT_SECONDS = 1
SCROLL_WAIT_SECONDS = 0.5

config = configparser.ConfigParser()
config.read(CONFIG_PATH, encoding="utf-8")

LOGIN_ID = config.get("auth", "login_id", fallback=os.getenv("LOGIN_ID"))
LOGIN_PASS = config.get("auth", "login_pass", fallback=os.getenv("LOGIN_PASS"))
ROOM_URL = config.get("settings", "url_room")
PARENT_CATEGORY = config.get("settings", "parent_category", fallback="")
ALBUM_NAME = config.get("settings", "text_album")
ALBUM_MATCH_MODE = config.get(
    "settings",
    "album_match_mode",
    fallback=DEFAULT_ALBUM_MATCH_MODE,
)


@contextmanager
def managed_browser():
    """ブラウザの起動と終了を管理する。"""
    browser = webdriver.Chrome()
    browser.implicitly_wait(SHORT_WAIT_SECONDS)
    try:
        yield browser
    finally:
        print("ブラウザを閉じています...")
        browser.quit()


def main():
    """画像一覧を取得してファイルへ保存する。"""
    validate_required_settings()

    try:
        with managed_browser() as browser:
            login_to_site(browser)
            navigate_to_album(browser)
            image_links = collect_image_links(browser)
            save_links_to_file(image_links)
            print("\n画像リストの取得が完了しました。")
    except Exception as error:
        print(f"処理中にエラーが発生しました: {error}", file=sys.stderr)
        raise


def validate_required_settings():
    """実行に必要な設定が揃っていることを確認する。"""
    missing_values = []

    if not LOGIN_ID:
        missing_values.append("LOGIN_ID")
    if not LOGIN_PASS:
        missing_values.append("LOGIN_PASS")
    if not ROOM_URL:
        missing_values.append("settings.url_room")
    if not ALBUM_NAME:
        missing_values.append("settings.text_album")

    if missing_values:
        missing_text = ", ".join(missing_values)
        raise ValueError(f"必須設定が不足しています: {missing_text}")


def login_to_site(browser):
    """サイトにログインする。"""
    print("ログインしています...")
    browser.get(LOGIN_URL)
    browser.find_element(By.NAME, "data[mail]").send_keys(LOGIN_ID)
    browser.find_element(By.NAME, "data[password]").send_keys(LOGIN_PASS)
    browser.find_element(By.NAME, "mode_login").click()
    dismiss_two_factor_notice(browser)
    print("ログインしました。")


def dismiss_two_factor_notice(browser):
    """任意の二段階認証のお知らせだけを閉じる。"""
    title_xpath = "//*[normalize-space(.)='二段階認証機能導入のお知らせ']"
    later_xpath = (
        "//*[normalize-space(.)='あとで設定する']"
        "[not(.//*[normalize-space(.)='あとで設定する'])]"
        " | //input[@value='あとで設定する']"
    )

    def click_later(driver):
        titles = driver.find_elements(By.XPATH, title_xpath)
        if not any(title.is_displayed() for title in titles):
            return False
        for element in driver.find_elements(By.XPATH, later_xpath):
            if element.is_displayed() and element.is_enabled():
                element.click()
                return element
        return False

    previous_wait = browser.timeouts.implicit_wait
    browser.implicitly_wait(0)
    try:
        try:
            button = WebDriverWait(
                browser, 3,
                ignored_exceptions=(StaleElementReferenceException, ElementClickInterceptedException),
            ).until(click_later)
        except TimeoutException:
            return False
        WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            EC.invisibility_of_element(button)
        )
        print("二段階認証のお知らせで「あとで設定する」を選択しました。")
        return True
    finally:
        browser.implicitly_wait(previous_wait)


def navigate_to_album(browser):
    """設定されたアルバムページを開く。"""
    print(f"アルバム「{ALBUM_NAME}」に移動しています...")
    browser.get(ROOM_URL)

    dismiss_two_factor_notice(browser)
    dismiss_notice_if_present(browser)
    open_category_panel(browser)
    open_parent_category_if_needed(browser)

    album_pattern, album_xpath = build_album_matcher(ALBUM_NAME, ALBUM_MATCH_MODE)
    candidate_links = find_album_candidates(browser, album_xpath)
    target_link = choose_album_link(candidate_links, album_pattern)

    if target_link is None:
        raise_album_not_found(ALBUM_NAME, ALBUM_MATCH_MODE, album_pattern, browser)

    click_album_link(browser, target_link)
    print("アルバムに移動しました。")


def dismiss_notice_if_present(browser):
    """任意表示のお知らせで、再表示を無効にして確認する。"""
    confirm_xpath = (
        ".//*[normalize-space(.)='確認しました']"
        "[not(.//*[normalize-space(.)='確認しました'])]"
        " | .//input[@value='確認しました']"
    )
    previous_wait = browser.timeouts.implicit_wait
    browser.implicitly_wait(0)
    try:
        try:
            notice_label = WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
                lambda driver: next(
                    (element for element in driver.find_elements(
                        By.CSS_SELECTOR, 'label.roomEntryModalHideCheckboxLabel')
                     if element.is_displayed() and element.is_enabled()),
                    False,
                )
            )
        except TimeoutException:
            return False

        # 他のフォームのチェックボックスを操作しないよう、お知らせ内に限定する。
        notice = notice_label.find_element(
            By.XPATH,
            "./ancestor::*[.//input[@type='checkbox']]"
            "[.//*[normalize-space(.)='確認しました' or @value='確認しました']][1]",
        )
        checkbox_id = notice_label.get_attribute("for")
        checkbox = (
            browser.find_element(By.ID, checkbox_id) if checkbox_id
            else notice_label.find_element(By.CSS_SELECTOR, "input[type='checkbox']")
        )
        if not checkbox.is_selected():
            checkbox_id = checkbox.get_attribute("id")
            labels = notice.find_elements(By.TAG_NAME, "label")
            label = next(
                (item for item in labels if checkbox_id
                 and item.get_attribute("for") == checkbox_id),
                None,
            )
            if label is None:
                labels = checkbox.find_elements(By.XPATH, "./ancestor::label[1]")
                label = labels[0] if labels else checkbox
            browser.execute_script("arguments[0].scrollIntoView({block: 'center'});", label)
            WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
                EC.element_to_be_clickable(label)
            ).click()
            WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
                EC.element_to_be_selected(checkbox)
            )

        confirm_button = WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            lambda driver: next(
                (element for element in notice.find_elements(By.XPATH, confirm_xpath)
                 if element.is_displayed() and element.is_enabled()),
                False,
            )
        )
        browser.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});", confirm_button
        )
        WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            EC.element_to_be_clickable(confirm_button)
        ).click()
        WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            EC.invisibility_of_element(confirm_button)
        )
        WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            EC.invisibility_of_element(notice_label)
        )
        print("お知らせの「今後表示しない」を有効にして閉じました。")
        return True
    finally:
        browser.implicitly_wait(previous_wait)


def open_category_panel(browser):
    """カテゴリパネルを開く。"""
    click_unobstructed_element(browser, (By.ID, "categoryBtn"))


def click_unobstructed_element(browser, locator):
    """固定ボタンやアニメーションとの重なりが解消してからクリックする。"""
    def try_click(driver):
        try:
            element = driver.find_element(*locator)
            if not element.is_displayed() or not element.is_enabled():
                return False
            unobstructed = driver.execute_script(
                """
                const element = arguments[0];
                element.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
                const rect = element.getBoundingClientRect();
                const x = (Math.max(0, rect.left) + Math.min(innerWidth, rect.right)) / 2;
                const y = (Math.max(0, rect.top) + Math.min(innerHeight, rect.bottom)) / 2;
                const topElement = document.elementFromPoint(x, y);
                return topElement !== null && element.contains(topElement);
                """,
                element,
            )
            if not unobstructed:
                return False
            element.click()
            return True
        except (NoSuchElementException, StaleElementReferenceException,
                ElementClickInterceptedException):
            return False

    WebDriverWait(browser, LONG_WAIT_SECONDS).until(
        try_click, message=f"要素の重なりが解消せずクリックできませんでした: {locator}"
    )


def open_parent_category_if_needed(browser):
    """親カテゴリが指定されていれば開く。"""
    if not PARENT_CATEGORY:
        print("サブフォルダの指定がないため、スキップします。")
        return

    print(f"サブフォルダ「{PARENT_CATEGORY}」に移動しています...")
    WebDriverWait(browser, LONG_WAIT_SECONDS).until(
        EC.presence_of_element_located((By.LINK_TEXT, PARENT_CATEGORY))
    ).click()
    time.sleep(ANIMATION_WAIT_SECONDS)


def build_album_matcher(album_name, match_mode):
    """アルバム照合用の正規表現と XPath を返す。"""
    if match_mode == "exact":
        print(f"完全一致モードでアルバムを照合中: {album_name}")
        pattern = rf"^{re.escape(album_name)}$"
        xpath = f"//a[text()='{album_name}']"
        return pattern, xpath

    print(
        "厳密マッチモード(strict)でアルバムを照合中: "
        f"^{re.escape(album_name)}\\(\\d+\\)$"
    )
    pattern = rf"^{re.escape(album_name)}\(\d+\)$"
    xpath = f"//a[starts-with(text(), '{album_name}')]"
    return pattern, xpath


def find_album_candidates(browser, album_xpath):
    """候補となるアルバムリンクを取得する。"""
    try:
        candidates = WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
            EC.visibility_of_all_elements_located((By.XPATH, album_xpath))
        )
    except TimeoutException:
        print("警告: 可視状態の候補が見つかりませんでした。すべての要素から検索します。")
        candidates = browser.find_elements(By.XPATH, album_xpath)

    print(f"検索された候補数: {len(candidates)}")
    for candidate in candidates:
        print(f"  - 候補テキスト: '{candidate.text}'")
    return candidates


def choose_album_link(candidate_links, album_pattern):
    """候補から条件に一致するアルバムリンクを返す。"""
    for candidate_link in candidate_links:
        if re.fullmatch(album_pattern, candidate_link.text):
            return candidate_link
    return None


def raise_album_not_found(album_name, match_mode, album_pattern, browser):
    """アルバムが見つからない場合の例外を送出する。"""
    mode_description = "完全一致" if match_mode == "exact" else "アルバム名(数字)"
    all_links = browser.find_elements(By.TAG_NAME, "a")
    print(f"デバッグ: ページ内の全リンク数: {len(all_links)}")
    raise RuntimeError(
        f"アルバム「{album_name}」が見つかりませんでした"
        f"（モード: {mode_description}）。正規表現: {album_pattern}"
    )


def click_album_link(browser, album_link):
    """アルバムリンクを画面中央へ寄せてクリックする。"""
    print(f"マッチ成功: '{album_link.text}' をクリックします。")
    browser.execute_script(
        "arguments[0].scrollIntoView({block: 'center'});",
        album_link,
    )
    time.sleep(SCROLL_WAIT_SECONDS)
    album_link.click()


def collect_image_links(browser):
    """全ページから重複のない画像リンクを収集する。"""
    unique_links = []
    seen_links = set()

    for _ in range(MAX_PAGE_COUNT):
        add_new_links(unique_links, seen_links, collect_links_from_current_page(browser))
        if not go_to_next_page(browser):
            break

    return unique_links


def add_new_links(unique_links, seen_links, page_links):
    """未取得のリンクだけを追加する。"""
    for link in page_links:
        if link in seen_links:
            continue
        seen_links.add(link)
        unique_links.append(link)


def go_to_next_page(browser):
    """次のページに移動する。"""
    try:
        next_link = browser.find_element(By.CSS_SELECTOR, 'a[rel="next"]')
    except NoSuchElementException:
        print("次のページはありません")
        return False

    browser.get(next_link.get_attribute("href"))
    return True


def collect_links_from_current_page(browser):
    """現在のページから画像リンクを取得する。"""
    photo_list = browser.find_element(By.ID, "photoListInner")
    photo_boxes = photo_list.find_elements(By.CSS_SELECTOR, "div.photoBox")
    image_links = []

    for photo_box in photo_boxes:
        image_link = collect_link_from_photo_box(browser, photo_box)
        if image_link is not None:
            image_links.append(image_link)

    return image_links


def collect_link_from_photo_box(browser, photo_box):
    """単一の画像ボックスからリンクを取得する。"""
    modal_opened = False

    try:
        target_element = photo_box.find_element(By.CSS_SELECTOR, "div.inner > div")
        browser.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_element)
        time.sleep(SCROLL_WAIT_SECONDS)
        target_element.click()
        modal_opened = True
        image_url = wait_for_image_url(browser)
        return f"{image_url}\n"
    except (NoSuchElementException, TimeoutException) as error:
        print(f"画像リンクの取得に失敗しました: {error}")
        return None
    finally:
        if modal_opened:
            close_image_modal_safely(browser)


def wait_for_image_url(browser):
    """モーダル内の画像 URL を取得する。"""
    WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "#imageWrap > img"))
    )
    return browser.find_element(By.CSS_SELECTOR, "#imageWrap > img").get_attribute("src")


def close_image_modal(browser):
    """画像モーダルを閉じる。"""
    WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "#modalHeader > span.close"))
    ).click()
    WebDriverWait(browser, SHORT_WAIT_SECONDS).until(
        EC.invisibility_of_element_located((By.CSS_SELECTOR, "#modalHeader > span.close"))
    )


def close_image_modal_safely(browser):
    """開いている画像モーダルがあれば閉じる。"""
    try:
        close_image_modal(browser)
    except TimeoutException:
        print("警告: 画像モーダルを閉じられませんでした。次の処理を継続します。")


def save_links_to_file(links):
    """リンクをファイルに上書き保存する。"""
    with open(OUTPUT_FILE_PATH, "w", encoding="utf-8") as file:
        file.writelines(links)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)
