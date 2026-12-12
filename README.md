# devinvest

CLI financeiro de terminal desenvolvido em Python puro para acompanhar o **Ibovespa**, ações da **B3**, **Dólar (USD/BRL)** e ações/índices da **Bolsa Americana (EUA)** diretamente no terminal, sem interface gráfica.

---

## O que é

O `devinvest` é uma aplicação TUI (*Text User Interface*) construída com `curses` e `urllib.request`, consumindo dados gratuitos da API pública do Yahoo Finance sem necessidade de bibliotecas pesadas.

### Principais recursos
- **Ibovespa (`^BVSP`) na abertura**: exibe cotação atual, variação, **valor de abertura**, **fechamento**, fechamento anterior, mínima e máxima do dia.
- **Gráfico no terminal**: renderização em alta resolução com caracteres Unicode Braille, eixos de preço e tempo, e cores para alta/queda.
- **Períodos configuráveis**: **`1D`**, **`5D`**, **`1M`**, **`6M`**, **`1A`** e **`5A`** (válido para Ibovespa, ações pesquisadas, Dólar e ativos americanos).
- **Maiores Altas e Maiores Quedas (B3)**: painéis na parte inferior da tela com os destaques do dia na bolsa brasileira.
- **Pesquisa, Dólar e Bolsa EUA**: janela modal acessível pela tecla `ESC` para buscar ações específicas (ex.: `PETR4`) ou por prefixo/nome (ex.: `PETR`), acessar o Dólar (`USDBRL=X`) ou navegar pelos principais índices e ações americanas.
- **Layout responsivo**: adapta a altura do resumo, o posicionamento dos períodos e as colunas dos painéis conforme o tamanho do terminal (mínimo `56x18`).

---

## Como instalar

### Requisitos
- Linux com terminal compatível com UTF-8 e cores
- **Python 3.10+**
- `curl` e `tar` (para instalação remota)

### Instalação rápida via `curl`

```bash
curl -fsSL https://raw.githubusercontent.com/gsaad2305/devInvest/main/install.sh | bash
```

O script `install.sh` instala o pacote em `~/.local/share/devinvest` e cria o comando executável em `~/.local/bin/devinvest`.

> Caso `~/.local/bin` ainda não esteja no seu `PATH`, adicione ao `~/.bashrc` ou `~/.zshrc`:
> ```bash
> export PATH="$HOME/.local/bin:$PATH"
> ```

### Instalação local (a partir do repositório clonado)

```bash
git clone https://github.com/gsaad2305/devInvest.git
cd devInvest
bash install.sh
```

### Executar o programa

```bash
devinvest
```

---

## Como utilizar

1. Ao abrir o `devinvest`, a tela principal exibe automaticamente:
   - **Topo**: nome do programa, ativo selecionado e período ativo.
   - **Resumo do ativo**: cotação atual, variação, abertura, fechamento, fechamento anterior, mínima, máxima, bolsa e os seletores de período (`1:1D` a `6:5A`).
   - **Gráfico central**: evolução do ativo no período selecionado.
   - **Painéis inferiores**: **Maiores Altas (B3)** à esquerda e **Maiores Quedas (B3)** à direita.
2. Para abrir o gráfico de uma ação listada em Altas ou Quedas, use `Tab` para alternar entre os dois painéis, `↑`/`↓` para navegar e `Enter` para abrir.
3. Para pesquisar qualquer ação, ver o Dólar ou consultar a Bolsa Americana, pressione **`ESC`**:
   - Digite o código ou parte do nome (ex.: `PETR4`, `PETR`, `VALE`, `AAPL`) e pressione `Enter` para abrir o item selecionado.
   - Se não houver resultado local para o termo digitado, pressionar `Enter` realiza a busca remota no Yahoo Finance.
   - Use `[F2]` para abrir o **Dólar (USD/BRL)** ou `[F3]` / `Tab` para listar os destaques da **Bolsa Americana (EUA)**.

---

## Atalhos

### Tela principal

| Tecla | Ação |
| --- | --- |
| `ESC` (ou `/`) | Abre a janela de pesquisa, Dólar e Bolsa Americana |
| `1` .. `6` | Seleciona o período: `1D`, `5D`, `1M`, `6M`, `1A`, `5A` |
| `←` / `→` | Alterna para o período anterior / próximo |
| `H` (ou `Home`) | Volta para o **Ibovespa (`^BVSP`)** |
| `D` | Abre diretamente o **Dólar (`USDBRL=X`)** |
| `Tab` | Alterna o foco entre **Maiores Altas** e **Maiores Quedas** |
| `↑` / `↓` | Move a seleção na lista de Altas/Quedas |
| `Enter` | Abre o gráfico da ação selecionada na lista |
| `R` | Atualiza os dados manualmente (limpa o cache e recarrega) |
| `Q` | Sai do programa |

### Janela modal (`ESC`)

| Tecla | Ação |
| --- | --- |
| `F1` | Aba **Buscar Ação** (B3 e global) |
| `F2` | Abre **Dólar (USD/BRL)** |
| `F3` | Aba **Bolsa EUA** (índices e ações americanas) |
| `F4` | Abre **Ibovespa (`^BVSP`)** |
| `Tab` | Alterna entre **Buscar Ação** e **Bolsa EUA** |
| `↑` / `↓` | Seleciona um item na lista |
| `Enter` | Abre o ativo selecionado (ou busca no Yahoo Finance se a lista estiver vazia) |
| `ESC` | Fecha a janela modal |

---

## Como ele atualiza

- **Atualização automática (a cada 5 minutos)**: enquanto o programa está aberto na tela principal, um verificador periódico checa a cada 1 segundo se já se passaram **5 minutos (`300 s`)** desde a última atualização e se o mercado do ativo atual está aberto:
  - **B3 (`^BVSP` e ações `.SA`)**: dias úteis, das `10:00` às `18:00` (horário de Brasília).
  - **Bolsa Americana (EUA)**: dias úteis, das `10:30` às `18:05` (horário de Brasília).
  - **Dólar (`USDBRL=X`)**: dias úteis (segunda a sexta).
  - Quando aberto, o cache em memória é limpo e o gráfico do ativo atual junto com as Maiores Altas/Quedas da B3 são recarregados automaticamente.
- **Atualização manual**: pressione **`R`** a qualquer momento na tela principal para forçar a atualização imediata.
