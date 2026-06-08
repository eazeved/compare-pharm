# Pague Menos Product Scraper

Scraper de produtos da farmácia [Pague Menos](https://www.paguemenos.com.br) que busca e extrai informações detalhadas de produtos com base em um termo de pesquisa.

Utiliza a API VTEX Intelligent Search — sem necessidade de browser ou Selenium.

## Dados extraídos

| Campo                | Descrição                                       |
| -------------------- | ----------------------------------------------- |
| `name`               | Nome completo do produto                        |
| `brand`              | Marca / fabricante                              |
| `product_id`         | ID interno do produto no VTEX                   |
| `sku_id`             | ID do SKU (variação)                            |
| `ean`                | Código de barras (EAN)                          |
| `product_reference`  | Referência do produto                           |
| `price`              | Preço de venda (R$)                             |
| `list_price`         | Preço de lista / "de" (R$)                      |
| `discount_percentage`| Percentual de desconto                          |
| `availability`       | Disponibilidade ("Disponível" / "Indisponível") |
| `description`        | Descrição do produto (texto limpo, até 500 car.)|
| `image_url`          | URL da imagem principal                         |
| `product_url`        | Link direto para a página do produto            |
| `category`           | Caminho da categoria                            |
| `seller`             | Nome do vendedor (marketplace)                  |
| `measurement_unit`   | Unidade de medida                               |
| `highlights`         | Destaques / selos do produto                    |

## Pré-requisitos

- Python 3.10 ou superior
- pip (gerenciador de pacotes Python)

## Instalação

```bash
cd paguemenos_scraper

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
python paguemenos_scraper.py "dipirona"
```

### Limitar número de páginas

```bash
python paguemenos_scraper.py "vitamina c" --max-pages 2
```

### Definir arquivo de saída

```bash
python paguemenos_scraper.py "protetor solar" --output resultados.csv
```

### Alterar itens por página (máx. 50)

```bash
python paguemenos_scraper.py "shampoo" --items-per-page 48
```

### Ajuda completa

```bash
python paguemenos_scraper.py --help
```

## Saída

O script gera um arquivo CSV (codificação UTF-8 com BOM para compatibilidade com Excel) contendo todos os produtos encontrados. O nome padrão do arquivo segue o formato:

```
paguemenos_<termo_busca>_<data_hora>.csv
```

## Exemplo de saída no terminal

```
🔍  Buscando produtos para: "dipirona"
──────────────────────────────────────────────────
📦  Total de produtos encontrados: 178
📄  Total de páginas: 8

  ✅  Página 1/8 — 24 produtos coletados (total acumulado: 24)
  ✅  Página 2/8 — 24 produtos coletados (total acumulado: 48)
  ...
  ✅  Página 8/8 — 10 produtos coletados (total acumulado: 178)

──────────────────────────────────────────────────
✅  178 produtos salvos em: paguemenos_dipirona_20260531_120000.csv
──────────────────────────────────────────────────
```

## Notas técnicas

- **API**: Utiliza a VTEX Intelligent Search API (`/api/io/_v/api/intelligent-search/product_search/`), que é a mesma API consumida pelo frontend do site.
- **Rate limiting**: O script respeita um intervalo de 1 segundo entre requisições.
- **Dependências mínimas**: Requer apenas a biblioteca `requests` (sem Selenium/Playwright).
- **Estabilidade**: A estrutura da API VTEX é estável e amplamente utilizada por diversas lojas. No entanto, mudanças no backend podem eventualmente afetar o scraper.
- Este scraper é destinado a uso pessoal e educacional. Respeite os termos de uso do site.

## Licença

MIT
