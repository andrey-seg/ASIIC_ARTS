#!/usr/bin/env python3
# /// script
# dependencies = [
#   "numpy",
# ]
# ///
"""
Árvore de Natal 3D em ASCII  (Python + pygame + numpy)

A cena é feita de milhares de pontos 3D (árvore, festão, bolas, presentes,
chão de neve e estrela). A cada quadro os pontos giram, recebem luz e são
desenhados como caracteres coloridos numa grade, como no estilo "ASCII art".

Sequência da animação:
  1. o chão de neve e a árvore crescem de baixo para cima
  2. o festão vermelho se enrola em espiral
  3. as bolas aparecem UMA POR UMA
  4. os presentes aparecem embaixo da árvore
  5. por último, a ESTRELA surge na ponta e começa a brilhar

Instalação:   pip install -r requirements.txt
Uso:          python main.py
Web:          pygbag main.py   (gera build/web para hospedar como site estático)
Teclas:       R = reiniciar   |   ESC = sair (desktop)
Opções:       --velocidade 1.5   (acelera a animação)
              --enfeites 35      (quantidade de bolas)
"""
import argparse
import asyncio
import math
import os
import sys

try:
    import numpy as np
    import pygame
except ImportError:
    print("Faltam bibliotecas. Instale com:\n    pip install pygame numpy")
    sys.exit(1)

# ------------------------------------------------------------------ ajustes
NO_NAVEGADOR = sys.platform == "emscripten"
PASTA = os.path.dirname(os.path.abspath(__file__))
FONTE_MONO = os.path.join(PASTA, "assets", "fonts", "DejaVuSansMono-Bold.ttf")
FONTE_TEXTO = os.path.join(PASTA, "assets", "fonts", "DejaVuSans-Bold.ttf")
LARGURA, ALTURA = 900, 960
FUNDO = (4, 6, 14)
RAMPA = " .:-=+*#%@"          # do mais escuro ao mais claro
PASSO = 0.018                 # distância entre pontos (menor = mais denso)

DIST_CAMERA = 4.3
FOCO = 1000
CENTRO_Y = 1.10
INCLINACAO = 0.22             # câmera um pouco de cima
VEL_GIRO = 0.45               # rad/s
LUZ = np.array([-0.55, 0.55, 0.65]); LUZ /= np.linalg.norm(LUZ)
MEIO = LUZ + np.array([0, 0, 1.0]); MEIO /= np.linalg.norm(MEIO)

# cronograma (segundos)
T_CHAO, T_ARVORE, DUR_ARVORE = 0.0, 0.4, 1.8
T_FESTAO, DUR_FESTAO = 2.4, 2.0
T_ENFEITES, INTERVALO_ENFEITE = 4.6, 0.32
INTERVALO_PRESENTE = 0.5

# camadas da copa: (y_base, y_topo, raio_base)
NIVEIS = [(0.28, 1.05, 0.98), (0.72, 1.45, 0.78),
          (1.10, 1.80, 0.57), (1.45, 2.08, 0.36)]
Y_ESTRELA = 2.24

CORES_BOLAS = [(225, 35, 40), (245, 185, 40), (45, 90, 225), (235, 110, 175),
               (205, 205, 220), (150, 70, 205), (245, 125, 30), (40, 190, 200)]


# ------------------------------------------------------------------ geometria
def raio_copa(y):
    r = 0.0
    for yb, yt, R in NIVEIS:
        if yb <= y <= yt:
            r = max(r, R * (yt - y) / (yt - yb))
    return r


def esfera(c, r):
    n = max(40, int(4 * math.pi * r * r / PASSO ** 2 * 1.8))
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    d = np.c_[np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)]
    return np.asarray(c) + r * d, d


def caixa(w, h, d):
    pts, nrm = [], []
    hw, hd = w / 2, d / 2

    def face(o, u, v, n):
        o, u, v = (np.array(x, float) for x in (o, u, v))
        nu = max(2, int(np.linalg.norm(u) / PASSO) + 1)
        nv = max(2, int(np.linalg.norm(v) / PASSO) + 1)
        s, t = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv))
        pts.append(o + s.reshape(-1, 1) * u + t.reshape(-1, 1) * v)
        nrm.append(np.tile(n, (nu * nv, 1)))

    face((-hw, h, -hd), (w, 0, 0), (0, 0, d), (0, 1, 0))
    face((-hw, 0, hd), (w, 0, 0), (0, h, 0), (0, 0, 1))
    face((-hw, 0, -hd), (w, 0, 0), (0, h, 0), (0, 0, -1))
    face((hw, 0, -hd), (0, 0, d), (0, h, 0), (1, 0, 0))
    face((-hw, 0, -hd), (0, 0, d), (0, h, 0), (-1, 0, 0))
    return np.concatenate(pts), np.concatenate(nrm)


def gira_y(v, ang):
    c, s = math.cos(ang), math.sin(ang)
    x, y, z = v[:, 0], v[:, 1], v[:, 2]
    return np.c_[x * c + z * s, y, -x * s + z * c]


def recua(u):
    """easing com leve 'pulo' (back-out) para os objetos surgirem."""
    k = 1.70158
    u = u - 1
    return 1 + (k + 1) * u ** 3 + k * u ** 2


# ------------------------------------------------------------------ nuvem de pontos
class Nuvem:
    CAMPOS = ("p", "n", "c", "t0", "dur", "a", "spec", "pop", "bb", "brilho")

    def __init__(self):
        self.l = {k: [] for k in self.CAMPOS}

    def add(self, p, n, cor, t0, dur=0.5, ancora=None, pop=False,
            spec=0.0, bb=False, brilho=False):
        p = np.asarray(p, float).reshape(-1, 3)
        k = len(p)
        if not k:
            return
        n = np.asarray(n, float).reshape(-1, 3)
        if len(n) == 1:
            n = np.repeat(n, k, 0)
        n = n / np.linalg.norm(n, axis=1, keepdims=True).clip(1e-9)
        cor = np.asarray(cor, float)
        if cor.ndim == 1:
            cor = np.tile(cor, (k, 1))
        a = p.copy() if ancora is None else np.tile(np.asarray(ancora, float), (k, 1))
        L = self.l
        L["p"].append(p); L["n"].append(n); L["c"].append(cor); L["a"].append(a)
        L["t0"].append(np.broadcast_to(np.asarray(t0, float), (k,)).copy())
        for nome, val in (("dur", dur), ("spec", spec), ("pop", pop),
                          ("bb", bb), ("brilho", brilho)):
            L[nome].append(np.full(k, val))

    def fechar(self):
        for k in self.CAMPOS:
            setattr(self, k, np.concatenate(self.l[k]))
        self.pop = self.pop.astype(bool)
        self.bb = self.bb.astype(bool)
        self.brilho = self.brilho.astype(bool)
        del self.l


# ------------------------------------------------------------------ montagem da cena
def montar(n_enfeites, seed=7):
    rng = np.random.default_rng(seed)
    nv = Nuvem()

    # chão de neve (abre do centro para fora)
    g = np.arange(-1.4, 1.4, PASSO * 1.2)
    X, Z = np.meshgrid(g, g)
    x, z = X.ravel(), Z.ravel()
    raio = np.hypot(x, z)
    borda = 1.35 + 0.06 * np.sin(np.arctan2(z, x) * 7)
    m = raio < borda
    x, z, raio = x[m], z[m], raio[m]
    y = 0.012 * rng.standard_normal(len(x))
    cor = np.array([170, 185, 210]) * rng.uniform(0.7, 1.0, (len(x), 1))
    nrm = np.c_[rng.normal(0, 0.12, len(x)), np.ones(len(x)), rng.normal(0, 0.12, len(x))]
    nv.add(np.c_[x, y, z], nrm, cor, T_CHAO + raio / 1.35 * 0.4, dur=0.2)

    # tronco
    th = np.linspace(0, 2 * math.pi, 60, endpoint=False)
    ys = np.arange(0, 0.32, PASSO)
    TH, YS = np.meshgrid(th, ys)
    nv.add(np.c_[0.13 * np.cos(TH.ravel()), YS.ravel(), 0.13 * np.sin(TH.ravel())],
           np.c_[np.cos(TH.ravel()), np.zeros(TH.size), np.sin(TH.ravel())],
           (115, 72, 38), T_ARVORE, dur=0.2)

    # copa: cones empilhados, com pontas caídas e textura de agulhas
    verdes = np.array([(28, 112, 48), (38, 142, 58), (22, 94, 40),
                       (60, 168, 72), (45, 128, 52)], float)
    for yb, yt, R in NIVEIS:
        h = yt - yb
        nlev = int(math.hypot(R, h) / PASSO)
        P, N = [], []
        for i in range(nlev + 1):
            f = i / nlev
            r = R * (1 - f)
            na = max(4, int(2 * math.pi * r / PASSO))
            t = rng.uniform(0, 2 * math.pi) + np.linspace(0, 2 * math.pi, na, endpoint=False)
            rr = r * (1 + 0.07 * np.sin(11 * t) * (1 - f) + rng.uniform(-0.05, 0.05, na))
            yy = yb + f * h - 0.09 * (1 - f) ** 4 * (0.5 + 0.5 * np.cos(11 * t))
            P.append(np.c_[rr * np.cos(t), yy, rr * np.sin(t)])
            N.append(np.c_[h * np.cos(t), np.full(na, R), h * np.sin(t)])
        P, N = np.concatenate(P), np.concatenate(N)
        N += rng.normal(0, 0.18, N.shape)          # luz "granulada" nas agulhas
        cor = verdes[rng.integers(0, len(verdes), len(P))] * rng.uniform(0.7, 1.15, (len(P), 1))
        nv.add(P, N, cor, T_ARVORE + P[:, 1] / 2.1 * DUR_ARVORE, dur=0.2)

    # festão vermelho em espiral (vai se desenrolando)
    s = np.linspace(0, 1, 1400)
    ys = 0.33 + s * 1.70
    ang = s * 2 * math.pi * 4.2
    rc = np.array([raio_copa(v) for v in ys]) + 0.03
    centro = np.c_[rc * np.cos(ang), ys, rc * np.sin(ang)]
    tub = np.linspace(0, 2 * math.pi, 10, endpoint=False)
    P, N, T = [], [], []
    for k in tub:
        rad = np.c_[np.cos(ang) * math.cos(k), np.full(len(s), math.sin(k)), np.sin(ang) * math.cos(k)]
        P.append(centro + 0.024 * rad); N.append(rad); T.append(T_FESTAO + s * DUR_FESTAO)
    P, N, T = np.concatenate(P), np.concatenate(N), np.concatenate(T)
    cor = np.where((np.tile(np.arange(len(s)), len(tub)) // 18 % 2)[:, None] == 0,
                   [[215, 30, 40]], [[175, 20, 30]])
    nv.add(P, N, cor, T, dur=0.15, spec=0.5)

    # bolas: aparecem uma por uma
    centros = []
    tentativas = 0
    while len(centros) < n_enfeites and tentativas < 5000:
        tentativas += 1
        y = rng.uniform(0.36, 1.88)
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.065, 0.09) * (1.15 - 0.35 * (y - 0.36) / 1.5)
        rc = raio_copa(y) + r * 0.45
        c = np.array([rc * math.cos(a), y, rc * math.sin(a)])
        if all(np.linalg.norm(c - c2) > r + r2 + 0.05 for c2, r2 in centros):
            centros.append((c, r))
    ordem = rng.permutation(len(centros))
    for i, k in enumerate(ordem):
        c, r = centros[k]
        P, N = esfera(c, r)
        base = np.array(CORES_BOLAS[rng.integers(len(CORES_BOLAS))], float)
        listra = (np.abs(N[:, 1]) < 0.18) & (rng.random() < 0.4)   # algumas com faixa
        cor = np.where(listra[:, None], [[250, 240, 220]], base[None, :])
        nv.add(P, N, cor, T_ENFEITES + i * INTERVALO_ENFEITE, dur=0.45,
               ancora=c, pop=True, spec=1.0)
        # ganchinho dourado
        nv.add(c + np.array([0, r + 0.012, 0]), (0, 1, 0), (230, 190, 80),
               T_ENFEITES + i * INTERVALO_ENFEITE + 0.15, dur=0.2)
    t_fim_enf = T_ENFEITES + len(centros) * INTERVALO_ENFEITE

    # presentes
    presentes = [  # ângulo, raio, (w,h,d), giro, cor, laço
        (25, 1.05, (0.34, 0.28, 0.34), 0.3, (200, 35, 45), (245, 200, 60)),
        (95, 1.12, (0.30, 0.22, 0.40), -0.4, (40, 150, 70), (230, 40, 50)),
        (160, 1.02, (0.38, 0.30, 0.30), 0.5, (60, 90, 210), (245, 200, 60)),
        (230, 1.10, (0.26, 0.34, 0.26), 0.1, (150, 70, 200), (240, 240, 240)),
        (300, 1.06, (0.32, 0.20, 0.32), -0.2, (235, 120, 40), (40, 150, 70)),
    ]
    t_pres = t_fim_enf + 0.3
    for i, (deg, rad, (w, h, d), giro, corc, corl) in enumerate(presentes):
        a = math.radians(deg)
        pos = np.array([rad * math.cos(a), 0.0, rad * math.sin(a)])
        P, N = caixa(w, h, d)
        laco = (np.abs(P[:, 0]) < w * 0.09) | (np.abs(P[:, 2]) < d * 0.09)
        cor = np.where(laco[:, None], [corl], [corc]).astype(float)
        t0 = t_pres + i * INTERVALO_PRESENTE
        nv.add(gira_y(P, giro) + pos, gira_y(N, giro), cor, t0, dur=0.5,
               ancora=pos, pop=True, spec=0.25)
        for dx in (-0.05, 0.05):
            P2, N2 = esfera((dx, h + 0.03, 0), 0.04)
            nv.add(gira_y(P2, giro) + pos, gira_y(N2, giro), corl, t0 + 0.12,
                   dur=0.4, ancora=pos + [0, h, 0], pop=True, spec=0.6)
    t_estrela = t_pres + len(presentes) * INTERVALO_PRESENTE + 0.5

    # estrela (sempre de frente para a câmera)
    Ro, Ri = 0.27, 0.115
    g = np.arange(-Ro, Ro, PASSO * 0.5)
    X, Y = np.meshgrid(g, g)
    x, y = X.ravel(), Y.ravel()
    rho = np.hypot(x, y)
    seg = 2 * math.pi / 5
    b = np.mod(np.arctan2(y, x) - math.pi / 2, seg)
    b = np.minimum(b, seg - b)                       # ângulo até a ponta mais próxima
    p1 = np.array([Ro, 0.0])
    p2 = np.array([Ri * math.cos(seg / 2), Ri * math.sin(seg / 2)])
    e = p2 - p1
    cr = lambda u, v: u[0] * v[1] - u[1] * v[0]
    lim = cr(p1, e) / (np.cos(b) * e[1] - np.sin(b) * e[0])
    m = rho <= lim
    x, y = x[m], y[m]
    P = np.c_[x, Y_ESTRELA + y, np.full(len(x), 0.12)]
    N = np.c_[x, y, np.full(len(x), 0.38)]
    nv.add(P, N, (255, 205, 50), t_estrela, dur=0.8,
           ancora=(0, Y_ESTRELA, 0.12), pop=True, spec=0.7, bb=True, brilho=True)

    nv.fechar()
    return nv, t_estrela


# ------------------------------------------------------------------ renderização
class Cena:
    def __init__(self, tela, n_enfeites):
        self.tela = tela
        self.fonte = pygame.font.Font(FONTE_MONO, 10)
        self.cw, self.ch = self.fonte.size("M")
        self.cols, self.rows = LARGURA // self.cw, ALTURA // self.ch
        self.cache = {}
        self.nv, self.t_estrela = montar(n_enfeites)
        self.t_msg = self.t_estrela + 1.4
        self._preparar_mensagem("Feliz Natal!")
        self.fonte_dica = pygame.font.Font(FONTE_TEXTO, 13)
        self.texto_dica = "R ou clique reinicia" if NO_NAVEGADOR else "R reinicia  •  ESC sai"
        rng = np.random.default_rng(1)
        n = 220
        self.neve = np.c_[rng.uniform(0, LARGURA, n), rng.uniform(0, ALTURA, n),
                          rng.uniform(25, 75, n), rng.uniform(0, 6.3, n), rng.random(n)]

    def _preparar_mensagem(self, texto, linhas=10):
        """Transforma o texto num 'mapa' de células para desenhá-lo em ASCII."""
        fonte = pygame.font.Font(FONTE_TEXTO, 120)
        img = fonte.render(texto, True, (255, 255, 255))
        img = img.subsurface(img.get_bounding_rect()).copy()   # corta as sobras
        proporcao = img.get_width() / img.get_height() * self.ch / self.cw
        n_cols = min(int(proporcao * linhas), self.cols - 4)
        n_rows = max(1, round(n_cols / proporcao))   # mantém a proporção se não couber
        peq = pygame.transform.smoothscale(img, (n_cols, n_rows))
        alfa = pygame.surfarray.array_alpha(peq).T / 255.0      # (linhas, colunas)
        rr, cc = np.nonzero(alfa > 0.3)
        self.msg_int = alfa[rr, cc]
        self.msg_frac = cc / max(1, n_cols - 1)                    # 0 = esquerda, 1 = direita
        col0 = (self.cols - n_cols) // 2
        lin0 = self.rows - n_rows - 3
        self.msg_cel = (rr + lin0) * self.cols + (cc + col0)
        self.msg_col = cc

    def _rot(self, v, ang, desloca):
        v = gira_y(v, ang)
        y = v[:, 1] - (CENTRO_Y if desloca else 0)
        c, s = math.cos(INCLINACAO), math.sin(INCLINACAO)
        return np.c_[v[:, 0], y * c - v[:, 2] * s, y * s + v[:, 2] * c]

    def _projeta(self, P):
        prof = DIST_CAMERA - P[:, 2]
        sx = LARGURA / 2 + FOCO * P[:, 0] / prof
        sy = ALTURA / 2 - 95 - FOCO * P[:, 1] / prof
        return sx, sy, prof

    def desenhar(self, t, dt):
        nv = self.nv
        idx = np.nonzero(t >= nv.t0)[0]
        cols, rows = self.cols, self.rows
        chars = np.zeros(cols * rows, np.int16)
        cores = np.zeros((cols * rows, 3))
        giro = t * VEL_GIRO

        if idx.size:
            u = np.clip((t - nv.t0[idx]) / nv.dur[idx], 0, 1)
            esc = np.where(nv.pop[idx], recua(u), 1.0)
            A = nv.a[idx]
            off = (nv.p[idx] - A) * esc[:, None]
            bb = nv.bb[idx]
            P = self._rot(A + off, giro, True)
            N = self._rot(nv.n[idx], giro, False)
            if bb.any():
                P[bb] = self._rot(A[bb], 0, True) + off[bb]
                N[bb] = nv.n[idx][bb]

            dif = np.clip(N @ LUZ, 0, 1)
            luz = 0.28 + 0.72 * dif
            esp = np.clip(N @ MEIO, 0, 1) ** 28 * nv.spec[idx]
            cor = nv.c[idx] * luz[:, None] + 255 * esp[:, None]
            br = nv.brilho[idx]
            if br.any():
                cor[br] *= 1.0 + 0.25 * math.sin(t * 6)
            cor = np.clip(cor, 0, 255)
            ci = np.clip(((luz + esp) * (len(RAMPA) - 1)).astype(int), 1, len(RAMPA) - 1)

            sx, sy, prof = self._projeta(P)
            c = (sx // self.cw).astype(int)
            r = (sy // self.ch).astype(int)
            ok = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
            cel = (r * cols + c)[ok]
            ordem = np.argsort(-prof[ok])               # do fundo para a frente
            chars[cel[ordem]] = ci[ok][ordem]
            cores[cel[ordem]] = cor[ok][ordem]

        # brilhinhos em volta da estrela
        if t > self.t_estrela + 0.6:
            cx, cy, _ = self._projeta(self._rot(np.array([[0, Y_ESTRELA, 0.12]]), 0, True))
            rng = np.random.default_rng(int(t * 8))
            for _ in range(10):
                a, d = rng.uniform(0, 6.3), rng.uniform(45, 110)
                c = int((cx[0] + d * math.cos(a)) // self.cw)
                r = int((cy[0] + d * math.sin(a) * 0.8) // self.ch)
                if 0 <= c < cols and 0 <= r < rows and chars[r * cols + c] == 0:
                    chars[r * cols + c] = rng.choice([4, 5, 6])
                    cores[r * cols + c] = (255, 225, 120)

        # neve caindo (só onde não tem nada na frente)
        nev = self.neve
        nev[:, 1] += nev[:, 2] * dt
        nev[:, 0] += np.sin(t * 1.3 + nev[:, 3]) * 12 * dt
        fora = nev[:, 1] > ALTURA
        nev[fora, 1] = 0
        c = (nev[:, 0] % LARGURA // self.cw).astype(int).clip(0, cols - 1)
        r = (nev[:, 1] // self.ch).astype(int).clip(0, rows - 1)
        cel = r * cols + c
        livre = chars[cel] == 0
        chars[cel[livre]] = np.where(nev[livre, 4] > 0.85, 6, 1)
        cores[cel[livre]] = (np.c_[nev[livre, 4]] * 0.5 + 0.5) * np.array([225, 230, 245])

        # mensagem final em ASCII: escreve da esquerda para a direita e brilha
        if t > self.t_msg:
            vis = self.msg_frac <= (t - self.t_msg) / 1.6
            cel = self.msg_cel[vis]
            inten = self.msg_int[vis]
            frac = self.msg_frac[vis]
            onda = 0.5 + 0.5 * np.sin(self.msg_col[vis] * 0.22 - t * 4.0)
            vermelho, dourado = np.array([235, 45, 50]), np.array([255, 200, 60])
            cor = vermelho + (dourado - vermelho) * frac[:, None]
            cor = np.clip(cor * (0.8 + 0.35 * onda[:, None]) * (0.6 + 0.4 * inten[:, None]), 0, 255)
            luz = np.clip(inten * (0.8 + 0.3 * onda), 0, 1)
            chars[cel] = np.clip((luz * (len(RAMPA) - 1)).astype(int), 2, len(RAMPA) - 1)
            cores[cel] = cor

        # desenha
        self.tela.fill(FUNDO)
        cheios = np.nonzero(chars)[0]
        q = (cores[cheios] // 8).astype(int)
        lista = []
        for k, ch, (qr, qg, qb) in zip(cheios.tolist(), chars[cheios].tolist(), q.tolist()):
            chave = (ch, qr, qg, qb)
            s = self.cache.get(chave)
            if s is None:
                s = self.fonte.render(RAMPA[ch], True, (qr * 8, qg * 8, qb * 8))
                self.cache[chave] = s
            lista.append((s, ((k % cols) * self.cw, (k // cols) * self.ch)))
        self.tela.blits(lista, False)

        dica = self.fonte_dica.render(self.texto_dica, True, (70, 75, 95))
        self.tela.blit(dica, (LARGURA - dica.get_width() - 12, ALTURA - 26))


async def main():
    ap = argparse.ArgumentParser(description="Árvore de Natal 3D em ASCII")
    ap.add_argument("--velocidade", type=float, default=1.0, help="multiplica a velocidade da animação")
    ap.add_argument("--enfeites", type=int, default=30, help="quantidade de bolas (padrão 30)")
    args, _ = ap.parse_known_args()

    pygame.init()
    tela = pygame.display.set_mode((LARGURA, ALTURA))
    pygame.display.set_caption("Árvore de Natal ASCII")
    cena = Cena(tela, args.enfeites)
    relogio = pygame.time.Clock()
    t = 0.0
    rodando = True
    while rodando:
        dt = min(relogio.tick(60) / 1000, 0.1)   # evita saltos se a janela/aba ficar parada
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE
                                          and not NO_NAVEGADOR):
                rodando = False
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_r:
                t = 0.0
            elif ev.type == pygame.MOUSEBUTTONDOWN and NO_NAVEGADOR:
                t = 0.0
        t += dt * args.velocidade
        cena.desenhar(t, dt)
        pygame.display.flip()
        await asyncio.sleep(0)          # obrigatório para rodar no navegador (pygbag)
    pygame.quit()


if __name__ == "__main__":
    asyncio.run(main())