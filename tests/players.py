"""ブラウザ上の1人のプレイヤーを操作する部品(ボットと自動テストで共用)

実際の画面をクリックして操作するので、UI の崩れや反応しないボタンもそのまま検出できる。
"""
TIMEOUT = 20_000   # PeerJS の接続待ちがあるので長め


class Player:
    def __init__(self, page, name):
        self.page = page
        self.name = name
        self.errors = []
        page.on('pageerror', lambda e: self.errors.append(f'[{name}] {e}'))
        page.on('console', lambda m: m.type == 'error' and self.errors.append(f'[{name}] console: {m.text}'))

    # ---------- 状態の読み取り(画面に見えている、この人用の状態 V) ----------
    def view(self, expr):
        return self.page.evaluate(expr)

    def phase(self):
        return self.view('V.phase')

    def my_id(self):
        return self.view('myId')

    def is_customer(self):
        return self.view('V.customerId === myId')

    def round_no(self):
        return self.view('V.roundNo')

    def active_panel(self):
        return self.view("document.querySelector('.panel.active')?.id")

    def wait_panel(self, panel_id, timeout=TIMEOUT):
        self.page.wait_for_selector(f'#{panel_id}.active', timeout=timeout)

    def wait_phase(self, phase, round_no=None, timeout=TIMEOUT):
        self.page.wait_for_function(
            '([ph, r]) => V.phase === ph && (r === null || V.roundNo === r)', arg=[phase, round_no], timeout=timeout)

    # ---------- 入店 ----------
    def host(self, base_url):
        self.page.goto(base_url)
        self.page.fill('#input-name', self.name)
        self.page.click('#btn-create')
        self.wait_panel('panel-room')
        return self.view('roomCode')

    def settings(self, rule, mode, laps=None):
        """ホストだけ: ルール('new' / 'classic')、注文の伝え方('text' / 'voice')、旧ルールの長さ(1 / 2)を選ぶ"""
        self.page.click(f'input[name="rule"][value="{rule}"] + span')
        self.page.click(f'input[name="mode"][value="{mode}"] + span')
        if laps:
            self.page.click(f'input[name="laps"][value="{laps}"] + span')

    def join(self, base_url, code):
        self.page.goto(f'{base_url}?room={code}')
        self.page.fill('#input-name', self.name)
        self.page.click('#btn-join')
        self.page.wait_for_function('V.players.some(p => p.id === myId)', timeout=TIMEOUT)

    def start(self):
        self.page.wait_for_selector('#btn-start:not([disabled])', timeout=TIMEOUT)
        self.page.click('#btn-start')

    # ---------- 客 ----------
    def order(self, hints):
        """文字モードの客: 3項目の一言を入れて注文する"""
        self.page.wait_for_selector('#form-order', timeout=TIMEOUT)
        for i, h in enumerate(hints):
            self.page.fill(f'#hint-{i}', h)
        self.page.click('#btn-order')

    def extra(self, draw):
        """2人協力の客: オーダーカードをもう1枚引くか決める"""
        self.page.click(f'[data-extra="{1 if draw else 0}"]')

    # ---------- 店員 ----------
    def answer(self, levels):
        """復唱・提供: 3項目の段階(0〜4)を選んで送る"""
        self.page.wait_for_selector('#picker', timeout=TIMEOUT)
        for i, lv in enumerate(levels):
            self.page.click(f'#picker .lv[data-i="{i}"][data-l="{lv}"]')
        self.page.click('#btn-answer')

    # ---------- ホスト ----------
    def next_round(self):
        self.page.wait_for_selector('#btn-next', timeout=TIMEOUT)
        self.page.click('#btn-next')

    def force_close(self):
        self.page.click('#btn-force')
