"""通しテスト:入店 → 注文 → 復唱 → マーカー → 提供 → レビュー → 最終結果

    .venv/bin/python tests/e2e.py              # 画面なしで実行
    .venv/bin/python tests/e2e.py --headed     # 4人分のウィンドウを開いて動きを見る
    .venv/bin/python tests/e2e.py --watch      # 窓を横に並べ、ゆっくり進めて観戦する
    .venv/bin/python tests/e2e.py --mode voice # 「声で伝える」だけを試す

既定では「文字で伝える」と「声で伝える」の両方を1周(4人なので4杯)ずつ通す。

4人のプレイヤーを別々のブラウザコンテキストで動かし、本物の P2P 通信で遊ぶ。
店員の答えはホストだけが知る正解から作るので、マーカーと得点を正確に確かめられる。
1杯目の各フェーズのスクリーンショットは test-results/ に保存される。
"""
import argparse
import os
import sys
import threading
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'dev'))
from players import Player  # noqa: E402
from serve import make_server, ROOT  # noqa: E402

NAMES = ['ホスト', 'たろう', 'はなこ', 'じろう']
OUT = os.path.join(ROOT, 'test-results')
MODE = 'text'


def step(msg):
    print(f'▶ {msg}', flush=True)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print(f'  ✓ {msg}', flush=True)


def shoot(players, label):
    for i, p in enumerate(players):
        p.page.screenshot(path=os.path.join(OUT, f'{MODE}-{label}-{i}-{p.name}.png'), full_page=True)


def pause(watch, sec=2.5):
    if watch:
        time.sleep(sec)


def guess_with(secret, k):
    """先頭から k 項目だけ正解と同じにした答え"""
    return [s if i < k else (s + 1) % 5 for i, s in enumerate(secret)]


def no_hscroll(p):
    return p.view('document.documentElement.scrollWidth <= innerWidth')


def play_round(host, players, r, watch, shots):
    for p in players:   # 前の杯のレビュー画面が残っていないこと
        p.page.wait_for_function('r => V.roundNo === r && V.phase !== "review"', arg=r, timeout=20_000)
    by_id = {p.my_id(): p for p in players}
    cust = by_id[host.view('gameState.customerId')]
    staff = [p for p in players if p is not cust]
    secret = host.view('gameState.secret')
    before = {p.name: host.view(f'gameState.players.find(x => x.id === "{p.my_id()}").score') for p in players}
    step(f'{r}杯目: 客は {cust.name}(正解 {secret})')

    check(cust.view('JSON.stringify(V.secret)') == str(secret).replace(' ', ''), '客にだけお好みカードが見えている')
    check(all(s.view('V.secret === undefined') for s in staff), '店員にはお好みカードの中身が届いていない')
    check(cust.page.locator('#secret-slip').is_visible() and not staff[0].page.locator('#secret-slip').count(),
          '伝票は客の画面にだけ出ている')

    if MODE == 'text':
        for p in players:
            p.wait_phase('order', r)
        if shots:
            shoot(players, '2-order')
        pause(watch)
        cust.order(['チーター', 'たくあん', 'ちょっぴり'])
        for p in staff:
            p.page.wait_for_selector('.pick-hint', timeout=20_000)
        check(staff[0].page.locator('.pick-hint').first.inner_text() == '客「チーター」', '店員の画面に客の一言が出た')
    for p in players:
        p.wait_phase('serve1', r)

    # 復唱: 3項目一致 / 1項目一致 / 0項目一致
    staff[0].answer(guess_with(secret, 3))
    staff[1].page.wait_for_function('V.answered1.length === 1')
    check(staff[1].view('Object.keys(V.answers1).length') == 0, '一斉公開まで、ほかの店員の答えは届かない')
    if shots:
        shoot(players, '3-serve1')
    pause(watch)
    staff[1].answer(guess_with(secret, 1))
    staff[2].answer(guess_with(secret, 0))
    for p in players:
        p.wait_phase('serve2', r)

    s0, s1, s2 = (s.my_id() for s in staff)
    m_own = staff[0].view(f'V.markers["{s0}"]')
    check(m_own == {'count': 1, 'z': 0, 'b': 1}, '完全一致の店員は自分のぶっちぎりマーカー1個が見える')
    m_other = staff[1].view(f'V.markers["{s0}"]')
    check(m_other == {'count': 1}, 'ほかの店員にはマーカーの個数だけが見える(種類は伏せられる)')
    check(staff[1].view(f'V.markers["{s1}"]') == {'count': 1, 'z': 1, 'b': 0}, '1項目一致で絶好調1個')
    check(staff[2].view(f'V.markers["{s2}"]') == {'count': 0, 'z': 0, 'b': 0}, '一致なしならマーカーなし')
    check(staff[2].view('Object.keys(V.answers1).length') == 3, '復唱は全員分が公開された')
    check(staff[1].page.locator('#picker .lv.on').count() == 3, '提供の選択は自分の復唱から始まる')
    check(all(no_hscroll(p) for p in players), '画面が横にはみ出していない')
    if shots:
        shoot(players, '4-serve2')
    pause(watch, 4)

    # 提供: 3項目 / 2項目 / 0項目
    staff[0].answer(guess_with(secret, 3))
    staff[1].answer(guess_with(secret, 2))
    staff[2].answer(guess_with(secret, 0))
    for p in players:
        p.wait_phase('review', r)
    after = {p.name: host.view(f'gameState.players.find(x => x.id === "{p.my_id()}").score') for p in players}
    gained = {n: after[n] - before[n] for n in after}
    expect = {staff[0].name: 5, staff[1].name: 2, staff[2].name: 0, cust.name: 5}
    check(gained == expect, f'得点: 完全一致+5 / 2項目+2 / なし0 / 客+5({gained})')
    check(all(p.view('Array.isArray(V.secret)') for p in players), 'レビューで正解が全員に公開された')
    if shots:
        shoot(players, '5-review')
    pause(watch, 4)
    host.next_round()
    return cust.name


def run(headed, watch=False, mode='text'):
    global MODE
    MODE = mode
    os.makedirs(OUT, exist_ok=True)
    srv = make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{srv.server_address[1]}/'

    with sync_playwright() as pw:
        browsers, players = [], []
        if watch:
            for i, name in enumerate(NAMES):
                br = pw.chromium.launch(channel='chrome', headless=False, slow_mo=300, args=[
                    f'--window-position={i * 505},0', '--window-size=500,900'])
                browsers.append(br)
                players.append(Player(br.new_context(no_viewport=True).new_page(), name))
        else:
            br = pw.chromium.launch(channel='chrome', headless=not headed, slow_mo=120 if headed else 0)
            browsers.append(br)
            for name in NAMES:
                ctx = br.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
                players.append(Player(ctx.new_page(), name))
        host, guests = players[0], players[1:]

        try:
            step(f'ホストがお店を開く(注文: {mode})')
            code = host.host(url)
            check(len(code) == 4, f'招待コードが発行された({code})')
            for g in guests:
                g.join(url, code)
            host.page.wait_for_function('gameState.players.length === 4')
            host.settings(mode, 1)
            guests[0].page.wait_for_function('([m]) => V.settings.mode === m && V.settings.laps === 1', arg=[mode])
            check(guests[0].page.locator(f'input[name="mode"][value="{mode}"]').is_checked(), 'ホストの設定がゲストの画面にも反映された')
            check(host.page.inner_text('#btn-start').endswith('全4杯)'), '4人・1周で全4杯')
            shoot(players[:2], '1-lobby')
            pause(watch)

            host.start()
            customers = []
            for r in range(1, 5):
                customers.append(play_round(host, players, r, watch, shots=(r == 1)))
            check(sorted(customers) == sorted(NAMES), f'全員が1回ずつ客を担当した({customers})')

            step('最終結果')
            for p in players:
                p.wait_panel('panel-final')
            total = host.view('gameState.players.reduce((a, p) => a + p.score, 0)')
            check(total == 48, f'星の合計が4杯×12で48({total})')
            check(host.page.locator('.rank-row').count() == 4, '順位表に4人分の行がある')
            check(host.page.locator('#btn-again').is_visible() and guests[0].page.locator('#btn-again').is_hidden(),
                  '「待機室に戻る」はホストにだけ出ている')
            shoot(players[:2], '6-final')
            pause(watch, 8)
            host.page.click('#btn-again')
            for p in players:
                p.wait_panel('panel-room')
            check(True, '全員が待機室に戻った')

            errors = [e for p in players for e in p.errors]
            check(not errors, 'ブラウザのエラーなし' if not errors else '\n'.join(errors))
            print(f'\n注文「{mode}」のテスト成功', flush=True)
            return 0
        except Exception as e:  # noqa: BLE001
            print(f'\n✗ 失敗: {e}', flush=True)
            for p in players:
                p.page.screenshot(path=os.path.join(OUT, f'FAIL-{mode}-{p.name}.png'), full_page=True)
                for err in p.errors:
                    print('  ', err)
            print(f'失敗時の画面: {OUT}/FAIL-*.png', flush=True)
            return 1
        finally:
            for br in browsers:
                br.close()
            srv.shutdown()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--headed', action='store_true', help='ブラウザ画面を表示して動きを見る')
    ap.add_argument('--watch', action='store_true', help='4人の窓を横に並べ、ゆっくり進めて観戦する')
    ap.add_argument('--mode', choices=['text', 'voice'], help='片方の伝え方だけ試す(既定は両方)')
    a = ap.parse_args()
    for m in ([a.mode] if a.mode else ['text', 'voice']):
        if run(a.headed or a.watch, a.watch, m):
            sys.exit(1)
    print('\n全テスト成功', flush=True)
