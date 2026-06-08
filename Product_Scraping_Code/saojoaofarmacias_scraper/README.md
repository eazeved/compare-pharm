# São João Farmácias Product Scraper

Scraper de produtos da [São João Farmácias](https://www.saojoaofarmacias.com.br) que busca e extrai informações detalhadas de produtos com base em um termo de pesquisa.

Utiliza a API VTEX Intelligent Search — sem necessidade de Selenium ou navegador.

## Dados extraídos

| Campo                | Descrição                                     |
| -------------------- | --------------------------------------------- |
| `name`               | Nome completo do produto                      |
| `brand`              | Marca / fabricante                            |
| `product_id`         | ID do produto na plataforma VTEX              |
| `sku_id`             | ID do SKU (variante)                          |
| `ean`                | Código de barras (EAN)                        |
| `product_reference`  | Referência do produto                         |
| `price`              | Preço de venda (R$)                           |
| `list_price`         | Preço de lista / "de" (R$)                    |
| `spot_price`         | Preço à vista (R$)                            |
| `discount_percentage`| Percentual de desconto                        |
| `description`        | Descrição do produto (texto limpo, sem HTML)  |
| `image_url`          | URL da imagem principal do produto            |
| `product_url`        | Link direto para a página do produto          |
| `category_1`         | Categoria principal (ex: "Medicamentos")      |
| `category_2`         | Subcategoria (ex: "Analgésicos")              |
| `category_3`         | Sub-subcategoria (ex: "Dor E Febre")          |
| `availability`       | Disponibilidade ("Disponível" / "Indisponível") |

## Pré-requisitos

- Python 3.10 ou superior
- pip (gerenciador de pacotes Python)

## Instalação

```bash
cd saojoaofarmacias_scraper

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
python saojoaofarmacias_scraper.py "dipirona"
```

### Limitar número de páginas

```bash
python saojoaofarmacias_scraper.py "vitamina c" --max-pages 2
```

### Definir arquivo de saída

```bash
python saojoaofarmacias_scraper.py "protetor solar" --output resultados.csv
```

### Alterar itens por página

```bash
python saojoaofarmacias_scraper.py "shampoo" --items-per-page 48
```

### Ajuda completa

```bash
python saojoaofarmacias_scraper.py --help
```

## Saída

O script gera um arquivo CSV (codificação UTF-8 com BOM para compatibilidade com Excel) contendo todos os produtos encontrados. O nome padrão do arquivo segue o formato:

```
saojoao_<termo_busca>_<data_hora>.csv
```

## Exemplo de saída no terminal

```
🔍  Buscando produtos para: "dipirona"
──────────────────────────────────────────────────
📦  Total de produtos encontrados: 116
📄  Total de páginas disponíveis: 5
📋  Páginas a serem coletadas: 3

  ✅  Página 1/5 — 24 produtos coletados (total acumulado: 24)
  ✅  Página 2/5 — 24 produtos coletados (total acumulado: 48)
  ✅  Página 3/5 — 24 produtos coletados (total acumulado: 72)

⏹️  Limite de páginas atingido (3).

──────────────────────────────────────────────────
✅  72 produtos salvos em: /home/user/saojoao_dipirona_20260531_120000.csv
──────────────────────────────────────────────────
```

## Notas técnicas

- **API**: Utiliza a VTEX Intelligent Search API (`/api/io/_v/api/intelligent-search/product_search/`), uma API REST pública que não requer autenticação.
- **Paginação**: A API VTEX limita os resultados a no máximo 50 páginas. Com 24 itens por página, é possível obter até 1.200 produtos por busca.
- **Rate limiting**: O script aguarda 1 segundo entre requisições para não sobrecarregar o servidor.
- **Dependência única**: Utiliza apenas a biblioteca `requests` — sem necessidade de Selenium, Playwright ou navegador headless.
- A estrutura da API pode mudar sem aviso prévio.

## Licença

MIT
