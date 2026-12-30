"""通しテスト:入店 → 注文 → 復唱 → マーカー → 提供 → レビュー → 最終結果

    .venv/bin/python tests/e2e.py              # 画面なしで実行
    .venv/bin/python tests/e2e.py --headed     # 4人分のウィンドウを開いて動きを見る
    .venv/bin/python tests/e2e.py --watch      # 窓を横に並べ、ゆっくり進めて観戦する
    .venv/bin/python tests/e2e.py --mode voice # 「声で伝える」だけを試す
    .venv/bin/python tests/e2e.py --rule coop  # 新ルールの2人協力だけを試す

既定では、旧ルール(classic・4人で1周)、新ルール(new・4人で2周)、新ルールの2人協力(coop・3周)を、
それぞれ「文字で伝える」と「声で伝える」の両方で通す。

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
RULE = 'classic'


def step(msg):
    print(f'▶ {msg}', flush=True)


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print(f'  ✓ {msg}', flush=True)


def shoot(players, label):
    for i, p in enumerate(players):
        p.page.screenshot(path=os.path.join(OUT, f'{RULE}-{MODE}-{label}-{i}-{p.name}.png'), full_page=True)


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
    check(m_own == {'count': 1, 'z': 0, 'b': 1}, '完全一致の店員は自分の3項目一致マーカー1個が見える')
    big, small = ('☆3', '☆1') if RULE == 'new' else ('ぶ', '絶')
    check(staff[0].page.locator('.recap-row .mk.b').inner_text() == big
          and staff[1].page.locator('.recap-row .mk.z').inner_text() == small, f'マーカーの表示は {small} と {big}')
    m_other = staff[1].view(f'V.markers["{s0}"]')
    check(m_other == {'count': 1}, 'ほかの店員にはマーカーの個数だけが見える(種類は伏せられる)')
    check(staff[1].view(f'V.markers["{s1}"]') == {'count': 1, 'z': 1, 'b': 0}, '1項目一致なら小さいマーカー1個')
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


def play_coop_round(host, players, r, watch, draw, k, shots):
    """2人協力の1杯。draw: オーダーカードをもう1枚引くか / k: 提供で当てる項目数"""
    for p in players:
        p.page.wait_for_function('r => V.roundNo === r && V.phase !== "review"', arg=r, timeout=20_000)
    cust = next(p for p in players if p.is_customer())
    staff = next(p for p in players if p is not cust)
    secret = host.view('gameState.secret')
    before = host.view('gameState.players.reduce((a, p) => a + p.score, 0)')
    step(f'{r}杯目: 客は {cust.name}(もう1枚{"引く" if draw else "引かない"}・{k}項目正解)')
    if MODE == 'text':
        cust.order(['チーター', 'たくあん', 'ちょっぴり'])
    staff.wait_phase('serve1', r)
    staff.answer(guess_with(secret, 1))
    for p in players:
        p.wait_phase('extra', r)
    check(staff.view('V.secret === undefined') and not staff.page.locator('[data-extra]').count(),
          '店員には正解も「もう1枚引く」ボタンも出ていない')
    if shots:
        shoot(players, '3b-extra')
    pause(watch)
    cust.extra(draw)
    if draw and MODE == 'text':
        for p in players:
            p.wait_phase('order2', r)
        if shots:
            shoot(players, '3c-order2')
        cust.order(['カメ', '真夏', '小雨'])
    for p in players:
        p.wait_phase('serve2', r)
        check(p.page.locator('.ticket').count() == (2 if draw else 1), f'{p.name}の画面のオーダーカードは{2 if draw else 1}枚')
    if draw and MODE == 'text':
        check(staff.page.locator('.pick-hint').first.inner_text() == '客「チーター」 → 「カメ」', '2回分の注文が見える')
    check(all(no_hscroll(p) for p in players), '画面が横にはみ出していない')
    if shots:
        shoot(players, '4-serve2')
    staff.answer(guess_with(secret, k))
    for p in players:
        p.wait_phase('review', r)
    gained = host.view('gameState.players.reduce((a, p) => a + p.score, 0)') - before
    check(gained == (10 if k == 3 else 2 * k), f'2人の合計が {gained}VP 増えた')
    pause(watch)
    host.next_round()
    return cust.name


def play_versus(host, guests, players, rule, mode, watch):
    laps = 1 if rule == 'classic' else 2
    host.settings(rule, mode, 1 if rule == 'classic' else None)
    guests[0].page.wait_for_function('([r, m]) => V.settings.rule === r && V.settings.mode === m', arg=[rule, mode])
    check(guests[0].page.locator(f'input[name="rule"][value="{rule}"]').is_checked()
          and guests[0].page.locator(f'input[name="mode"][value="{mode}"]').is_checked(), 'ホストの設定がゲストの画面にも反映された')
    check(host.page.locator('#setting-laps').is_visible() == (rule == 'classic'), '長さを選べるのは旧ルールだけ')
    total_rounds = 4 * laps
    host.page.wait_for_function('t => document.querySelector("#btn-start").textContent.endsWith(t)', arg=f'全{total_rounds}杯)')
    first = NAMES[0]
    if rule == 'new':
        first = NAMES[2]
        host.page.select_option('#select-first', label=first)
    shoot(players[:2], '1-lobby')
    pause(watch)
    host.start()
    customers = [play_round(host, players, r, watch, shots=(r == 1)) for r in range(1, total_rounds + 1)]
    i = NAMES.index(first)
    check(customers == (NAMES[i:] + NAMES[:i]) * laps, f'{first}から順番に{laps}回ずつ客を担当した')

    step('最終結果')
    for p in players:
        p.wait_panel('panel-final')
    total = host.view('gameState.players.reduce((a, p) => a + p.score, 0)')
    check(total == 12 * total_rounds, f'得点の合計が{total_rounds}杯×12で{total}')
    check(host.page.locator('.rank-row').count() == 4, '順位表に4人分の行がある')
    check(('VP' in host.page.inner_text('#ranking')) == (rule == 'new'), '得点の単位がルールに合っている')


def play_coop(host, guests, players, mode, watch):
    host.settings('new', mode)
    host.page.wait_for_function('document.querySelector("#btn-start").textContent === "開店する(2人で協力・全6杯)"')
    check(True, '2人なら協力・全6杯になる')
    shoot(players, '1-lobby')
    host.start()
    plan = [(True, 3), (False, 3), (True, 2), (False, 1), (False, 0), (True, 3)]
    customers = [play_coop_round(host, players, r, watch, d, k, r == 1) for r, (d, k) in enumerate(plan, 1)]
    check(customers == NAMES[:2] * 3, '3回ずつ交代で客を担当した')
    step('最終結果')
    for p in players:
        p.wait_panel('panel-final')
        check('36' in p.page.inner_text('.coop-total') and 'ほうれん草トッピング' in p.page.inner_text('.tier.on'),
              f'{p.name}の画面: 合計36VPで「ほうれん草トッピング」')


def run(headed, watch=False, mode='text', rule='classic'):
    global MODE, RULE
    MODE, RULE = mode, rule
    names = NAMES[:2] if rule == 'coop' else NAMES
    os.makedirs(OUT, exist_ok=True)
    srv = make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{srv.server_address[1]}/'

    with sync_playwright() as pw:
        browsers, players = [], []
        if watch:
            for i, name in enumerate(names):
                br = pw.chromium.launch(channel='chrome', headless=False, slow_mo=300, args=[
                    f'--window-position={i * 505},0', '--window-size=500,900'])
                browsers.append(br)
                players.append(Player(br.new_context(no_viewport=True).new_page(), name))
        else:
            br = pw.chromium.launch(channel='chrome', headless=not headed, slow_mo=120 if headed else 0)
            browsers.append(br)
            for name in names:
                ctx = br.new_context(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
                players.append(Player(ctx.new_page(), name))
        host, guests = players[0], players[1:]

        try:
            step(f'ホストがお店を開く(ルール: {rule} / 注文: {mode})')
            code = host.host(url)
            check(len(code) == 4, f'招待コードが発行された({code})')
            for g in guests:
                g.join(url, code)
            host.page.wait_for_function(f'gameState.players.length === {len(names)}')
            if rule == 'coop':
                play_coop(host, guests, players, mode, watch)
            else:
                play_versus(host, guests, players, rule, mode, watch)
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
            print(f'\n{rule}・{mode} のテスト成功', flush=True)
            return 0
        except Exception as e:  # noqa: BLE001
            print(f'\n✗ 失敗: {e}', flush=True)
            for p in players:
                p.page.screenshot(path=os.path.join(OUT, f'FAIL-{rule}-{mode}-{p.name}.png'), full_page=True)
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
    ap.add_argument('--rule', choices=['classic', 'new', 'coop'], help='1つのルールだけ試す(既定は全部)')
    a = ap.parse_args()
    for r in ([a.rule] if a.rule else ['classic', 'new', 'coop']):
        for m in ([a.mode] if a.mode else ['text', 'voice']):
            if run(a.headed or a.watch, a.watch, m, r):
                sys.exit(1)
    print('\n全テスト成功', flush=True)
