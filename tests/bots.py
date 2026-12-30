"""テスト用ボット:あなたのお店に入店して、客・店員として自動で遊ぶ

    # 1. 開発サーバーを起動して、ブラウザでお店を開く(招待コードを控える)
    python3 dev/serve.py
    # 2. 別のターミナルでボットを3体入店させる(ウィンドウが開いて動きが見える)
    .venv/bin/python tests/bots.py ABCD

ホスト(あなた)が開店すればボットも遊び始める。声モードの客になったボットは喋れないので、
店員側で適当に予想してください。Ctrl+C で終了。
"""
import argparse
import os
import random
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from players import Player  # noqa: E402

BOT_NAMES = ['ボット・麺太', 'ボット・油子', 'ボット・濃男', 'ボット・海苔', 'ボット・味玉', 'ボット・ほうれん']
WORDS = ['チーター', 'カメ', 'ドカン', 'ふわふわ', '真夏', '小雨', '数学', 'カレー', '100円', '北海道', 'ジェットコースター', '牛乳']


def act(bot, done):
    """今の画面を見て、まだやっていないことを1つやる。done: 済ませた操作"""
    phase = bot.phase()
    key = (phase, bot.round_no())
    if key in done:
        return
    cust = bot.is_customer()
    if phase == 'extra' and cust:
        time.sleep(random.uniform(1, 3))
        bot.extra(random.random() < 0.5)
    elif phase in ('order', 'order2') and cust:
        time.sleep(random.uniform(2, 5))
        bot.order(random.sample(WORDS, 3))
    elif phase in ('serve1', 'serve2') and not cust:
        flag = 'answered1' if phase == 'serve1' else 'answered2'
        if bot.view(f'V.{flag}.includes(myId)'):
            done.add(key)
            return
        time.sleep(random.uniform(1, 4))
        bot.answer([random.randrange(5) for _ in range(3)])
    else:
        return
    done.add(key)
    print(f'  {bot.name}: {phase} を完了', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('room', help='4文字の招待コード')
    ap.add_argument('-n', '--count', type=int, default=3, help='ボットの数(既定 3)')
    ap.add_argument('--url', default='http://localhost:8000/', help='ゲームのURL')
    ap.add_argument('--headless', action='store_true', help='ウィンドウを開かずに動かす')
    args = ap.parse_args()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=args.headless, slow_mo=60)
        bots = []
        for name in BOT_NAMES[:args.count]:
            ctx = browser.new_context(viewport={'width': 390, 'height': 760})
            bot = Player(ctx.new_page(), name)
            bot.join(args.url, args.room.upper())
            print(f'{name} が入店しました', flush=True)
            bots.append((bot, set()))

        print('ホストが開店するのを待っています(Ctrl+C で終了)', flush=True)
        try:
            while True:
                for bot, done in bots:
                    if bot.active_panel() == 'panel-lobby':
                        print('お店が閉じられたので終了します')
                        return
                    try:
                        act(bot, done)
                    except Exception as e:  # noqa: BLE001  フェーズが途中で進んだ等。次の周回でやり直す
                        print(f'  {bot.name}: {e.__class__.__name__}(再試行します)', flush=True)
                for bot, _ in bots:
                    for err in bot.errors:
                        print('  ブラウザのエラー:', err)
                    bot.errors.clear()
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            browser.close()


if __name__ == '__main__':
    main()
