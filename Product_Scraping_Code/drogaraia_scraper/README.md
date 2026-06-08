# Droga Raia Product Scraper

Scraper de produtos da farmácia [Droga Raia](https://www.drogaraia.com.br) que busca e extrai informações detalhadas de produtos com base em um termo de pesquisa.

O site possui proteção anti-bot Akamai — o scraper utiliza a biblioteca `curl-cffi` para contornar essa proteção via impersonação de TLS fingerprint do Chrome.

## Dados extraídos

| Campo                 | Descrição                                      |
| --------------------- | ---------------------------------------------- |
| `name`                | Nome completo do produto                       |
| `brand`               | Marca / fabricante                             |
| `sku`                 | Código SKU do produto                          |
| `price`               | Preço (R$)                                     |
| `description`         | Descrição curta do produto                     |
| `product_description` | Descrição detalhada (bula / modo de uso)        |
| `image_url`           | URL da imagem do produto                       |
| `product_url`         | Link direto para a página do produto           |
| `category_1`          | Categoria principal (ex: "Medicamentos")       |
| `category_2`          | Subcategoria (ex: "Remédios")                  |
| `category_3`          | Sub-subcategoria (ex: "Para dor e febre")      |
| `is_kit`              | Se o produto é um kit                          |
| `num_variants`        | Número de variantes do produto                 |
| `availability`        | Disponibilidade do produto                     |

## Pré-requisitos

- Python 3.10 ou superior
- pip (gerenciador de pacotes Python)

## Instalação

```bash
cd drogaraia_scraper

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
python drogaraia_scraper.py "dipirona"
```

### Limitar número de páginas

```bash
python drogaraia_scraper.py "shampoo" --max-pages 3
```

### Definir arquivo de saída

```bash
python drogaraia_scraper.py "protetor solar" --output resultados.csv
```

### Alterar itens por página

```bash
python drogaraia_scraper.py "vitamina c" --items-per-page 24
```

### Ajuda completa

```bash
python drogaraia_scraper.py --help
```

## Saída

O script gera um arquivo CSV (codificação UTF-8 com BOM para compatibilidade com Excel) contendo todos os produtos encontrados. O nome padrão do arquivo segue o formato:

```
drogaraia_<termo_busca>_<data_hora>.csv
```

## Exemplo de saída no terminal

```
🔍  Buscando produtos para: "dipirona"
──────────────────────────────────────────────────
📦  Total de produtos encontrados: 40
📄  Total de páginas: 1

  ✅  Página 1/1 — 40 produtos coletados (total acumulado: 40)

──────────────────────────────────────────────────
✅  40 produtos salvos em: /home/user/drogaraia_dipirona_20260531_120000.csv
──────────────────────────────────────────────────
```

## Notas técnicas

- O site utiliza proteção anti-bot **Akamai**, que bloqueia `curl`, `requests` e navegadores headless (Playwright/Selenium).
- A biblioteca `curl-cffi` contorna essa proteção por impersonar o TLS fingerprint do Chrome.
- O scraper usa a API **GraphQL** interna do site (`/api/next/busca/graphql`) com a query `SearchProductsV4`.
- O intervalo entre requisições é de 1.5 segundos para não sobrecarregar o servidor.
- A estrutura da API pode mudar sem aviso prévio.
- Este scraper é destinado a uso pessoal e educacional. Respeite os termos de uso do site.

## Licença

MIT
