"""Gráfico de colunas empilhadas das entregas por hora (RF-15), desenhado no servidor em SVG.

Sem biblioteca de JavaScript nem CDN (RNF-04). Regras de desenho: colunas de no máximo 24 px,
canto arredondado de 4 px só na ponta de cima, 2 px de folga entre os segmentos, grade em linha
fina e sólida, total escrito no topo de cada coluna e tabela equivalente na página.
"""

from __future__ import annotations

import math

LARGURA_MAXIMA_COLUNA = 24
FOLGA = 2
RAIO = 4


def teto_redondo(valor: int) -> tuple[int, int]:
    """Topo do eixo e passo das marcas: 1, 2 ou 5 vezes uma potência de 10, com 4 a 5 marcas."""
    if valor <= 0:
        return 4, 1
    bruto = valor / 4
    potencia = 10 ** math.floor(math.log10(bruto))
    for fator in (1, 2, 5, 10):
        passo = fator * potencia
        if passo >= bruto:
            break
    passo = max(1, int(passo))
    return passo * math.ceil(valor / passo), passo


def _caminho_topo_arredondado(x: float, y: float, largura: float, altura: float) -> str:
    """Retângulo com os dois cantos de cima arredondados e a base reta."""
    r = min(RAIO, largura / 2, altura)
    return (
        f"M{x:.1f},{y + altura:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
        f"H{x + largura - r:.1f} Q{x + largura:.1f},{y:.1f} {x + largura:.1f},{y + r:.1f} "
        f"V{y + altura:.1f} Z"
    )


def colunas_empilhadas(linhas: list[dict], series: list[tuple[str, str]], largura: int = 640, altura: int = 240) -> dict:
    """Geometria pronta para o template. linhas: [{"hora": 10, "refeicoes": 3, ...}, ...]."""
    esquerda, direita, topo, base = 44, 8, 22, 28
    area_largura = largura - esquerda - direita
    area_altura = altura - topo - base
    totais = [sum(linha[chave] for chave, _ in series) for linha in linhas]
    maximo, passo = teto_redondo(max(totais, default=0))
    escala = area_altura / maximo
    faixa = area_largura / max(len(linhas), 1)
    largura_coluna = min(LARGURA_MAXIMA_COLUNA, faixa * 0.6)
    linha_base = topo + area_altura

    marcas = [
        {"y": round(linha_base - valor * escala, 1), "rotulo": f"{valor:,}".replace(",", ".")}
        for valor in range(0, maximo + 1, passo)
    ]
    colunas = []
    for indice, (linha, total) in enumerate(zip(linhas, totais)):
        centro = esquerda + faixa * indice + faixa / 2
        x = centro - largura_coluna / 2
        cursor = linha_base
        segmentos = []
        desenhaveis = [(n, chave, rotulo, linha[chave]) for n, (chave, rotulo) in enumerate(series) if linha[chave] > 0]
        for posicao, (n, chave, rotulo, valor) in enumerate(desenhaveis):
            altura_segmento = valor * escala
            y = cursor - altura_segmento
            # Folga de 2 px na cor da superfície entre um segmento e o de baixo.
            altura_visivel = altura_segmento - (FOLGA if posicao > 0 else 0)
            if altura_visivel > 0.5:
                ultimo = posicao == len(desenhaveis) - 1
                segmentos.append({
                    "serie": n + 1,
                    "rotulo": rotulo,
                    "valor": valor,
                    "caminho": _caminho_topo_arredondado(x, y, largura_coluna, altura_visivel) if ultimo else None,
                    "x": round(x, 1), "y": round(y, 1),
                    "largura": round(largura_coluna, 1), "altura": round(altura_visivel, 1),
                })
            cursor = y
        detalhe = ", ".join(f"{rotulo}: {linha[chave]}" for chave, rotulo in series)
        colunas.append({
            "centro": round(centro, 1),
            "rotulo": f"{linha['hora']}h",
            "valores": [linha[chave] for chave, _ in series],
            "total": total,
            "y_total": round(cursor - 6, 1),
            "segmentos": segmentos,
            "descricao": f"{linha['hora']}h: {total} no total. {detalhe}.",
            "faixa_x": round(esquerda + faixa * indice, 1),
            "faixa_largura": round(faixa, 1),
        })
    return {
        "largura": largura,
        "altura": altura,
        "esquerda": esquerda,
        "direita": largura - direita,
        "linha_base": linha_base,
        "topo": topo,
        "altura_area": area_altura,
        "x_marcas": esquerda - 6,
        "marcas": marcas,
        "colunas": colunas,
        "rotulo_y": linha_base + 18,
    }
