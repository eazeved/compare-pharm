# Preço Popular Product Scraper

Scraper de produtos da farmácia [Preço Popular](https://www.precopopular.com.br) que busca e extrai informações detalhadas de produtos com base em um termo de pesquisa.

O site utiliza a plataforma **VTEX** e este scraper consome a API pública **Intelligent Search** para obter os dados de forma eficiente, sem necessidade de navegação via browser.

## Dados extraídos

| Campo                | Descrição                                      |
| -------------------- | ---------------------------------------------- |
| `name`               | Nome completo do produto                       |
| `brand`              | Marca / fabricante                             |
| `product_id`         | ID do produto na plataforma VTEX               |
| `product_reference`  | Referência interna do produto                  |
| `ean`                | Código de barras (EAN)                         |
| `description`        | Descrição do produto (texto limpo, até 500 chars) |
| `price`              | Preço atual de venda (R$)                      |
| `list_price`         | Preço de tabela / "de" (R$)                    |
| `spot_price`         | Preço à vista (R$)                             |
| `discount_percentage`| Percentual de desconto                         |
| `discount_value`     | Valor do desconto (R$)                         |
| `installments`       | Parcelamento (ex: "3x de R$ 10.00")            |
| `availability`       | Disponibilidade do produto                     |
| `image_url`          | URL da imagem do produto                       |
| `product_url`        | Link direto para a página do produto           |
| `category`           | Caminho da categoria (ex: "/Medicamentos/Dor e Febre/") |
| `tags`               | Tags e destaques do produto                    |
| `promotions`         | Promoções ativas                               |

## Pré-requisitos

- Python 3.10 ou superior
- pip (gerenciador de pacotes Python)

## Instalação

```bash
# Clone ou copie o projeto
cd precopopular_scraper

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
python precopopular_scraper.py "dipirona"
```

### Limitar número de páginas

```bash
python precopopular_scraper.py "vitamina c" --max-pages 2
```

### Definir arquivo de saída

```bash
python precopopular_scraper.py "protetor solar" --output resultados.csv
```

### Alterar itens por página (1 a 50)

```bash
python precopopular_scraper.py "shampoo" --items-per-page 24
```

### Ajuda completa

```bash
python precopopular_scraper.py --help
```

## Saída

O script gera um arquivo CSV (codificação UTF-8 com BOM para compatibilidade com Excel) contendo todos os produtos encontrados. O nome padrão do arquivo segue o formato:

```
precopopular_<termo_busca>_<data_hora>.csv
```

## Exemplo de saída no terminal

```
🔍  Buscando produtos para: "dipirona"
──────────────────────────────────────────────────
📦  Total de produtos encontrados: 129
📄  Total de páginas: 3

  ✅  Página 1/3 — 50 produtos coletados (total acumulado: 50)
  ✅  Página 2/3 — 50 produtos coletados (total acumulado: 100)
  ✅  Página 3/3 — 29 produtos coletados (total acumulado: 129)

──────────────────────────────────────────────────
✅  129 produtos salvos em: /home/user/precopopular_dipirona_20260531_120000.csv
──────────────────────────────────────────────────
```

## Notas

- O script respeita um intervalo de 1 segundo entre requisições para não sobrecarregar o servidor.
- Os dados são obtidos da API VTEX Intelligent Search — a estrutura pode mudar sem aviso prévio.
- A API VTEX limita a paginação em até 50 páginas (2.500 produtos com 50 por página).
- Este scraper é destinado a uso pessoal e educacional. Respeite os termos de uso do site.

## Licença

MIT
