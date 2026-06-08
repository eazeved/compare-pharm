# Panvel.com Product Scraper

Scraper de produtos da farmácia [Panvel](https://www.panvel.com) que busca e extrai informações detalhadas de produtos com base em um termo de pesquisa.

## Dados extraídos

| Campo                | Descrição                                  |
| -------------------- | ------------------------------------------ |
| `name`               | Nome completo do produto                   |
| `brand`              | Marca / fabricante                         |
| `panvel_code`        | Código interno Panvel                      |
| `presentation`       | Apresentação (ex: "20 comprimidos")        |
| `original_price`     | Preço original (R$)                        |
| `deal_price`         | Preço promocional (R$)                     |
| `price_per_unit`     | Preço por unidade (R$)                     |
| `discount_percentage`| Percentual de desconto                     |
| `discount_value`     | Valor do desconto (R$)                     |
| `image_url`          | URL da imagem do produto                   |
| `product_url`        | Link direto para a página do produto       |
| `category_1`         | Categoria principal (ex: "Medicamentos")   |
| `category_2`         | Subcategoria (ex: "Dor e Febre")           |
| `category_3`         | Sub-subcategoria                           |
| `tags`               | Tags (ex: "PROMOTION")                     |
| `availability`       | Disponibilidade do produto                 |

## Pré-requisitos

- Python 3.10 ou superior
- pip (gerenciador de pacotes Python)

## Instalação

```bash
# Clone ou copie o projeto
cd panvel_scraper

# (Opcional) Crie um ambiente virtual
python3 -m venv venv
source venv/bin/activate   # Linux/macOS
# venv\Scripts\activate    # Windows

# Instale as dependências
pip install -r requirements.txt
```

## Uso

### Busca básica

```bash
python panvel_scraper.py "dipirona"
```

### Limitar número de páginas

```bash
python panvel_scraper.py "vitamina c" --max-pages 2
```

### Definir arquivo de saída

```bash
python panvel_scraper.py "protetor solar" --output resultados.csv
```

### Alterar itens por página (16, 24 ou 48)

```bash
python panvel_scraper.py "shampoo" --items-per-page 16
```

### Ajuda completa

```bash
python panvel_scraper.py --help
```

## Saída

O script gera um arquivo CSV (codificação UTF-8 com BOM para compatibilidade com Excel) contendo todos os produtos encontrados. O nome padrão do arquivo segue o formato:

```
panvel_<termo_busca>_<data_hora>.csv
```

## Exemplo de saída no terminal

```
🔍  Buscando produtos para: "dipirona"
──────────────────────────────────────────────────
📦  Total de produtos encontrados: 116
📄  Total de páginas: 3

  ✅  Página 1/3 — 48 produtos coletados (total acumulado: 48)
  ✅  Página 2/3 — 48 produtos coletados (total acumulado: 96)
  ✅  Página 3/3 — 20 produtos coletados (total acumulado: 116)

──────────────────────────────────────────────────
✅  116 produtos salvos em: /home/user/panvel_dipirona_20260531_120000.csv
──────────────────────────────────────────────────
```

## Notas

- O script respeita um intervalo de 1 segundo entre requisições para não sobrecarregar o servidor.
- Os dados são obtidos da API interna da Panvel — a estrutura pode mudar sem aviso prévio.
- Este scraper é destinado a uso pessoal e educacional. Respeite os termos de uso do site.

## Licença

MIT
