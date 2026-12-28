import json
import os
import platform
import shutil
import subprocess
import unicodedata

ARQUIVO_PADRAO = "clientes.json"
ARQUIVO_IMPRESSAO = "relatorio_clientes.txt"

CAMPOS = {
    "nome": str,
    "email": str,
    "cidade": str,
    "idade": int,
}
CAMPOS_TEXTO = [campo for campo, tipo in CAMPOS.items() if tipo is str]


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFKD", texto)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return sem_acento.casefold().strip()


class Cadastro:
    def __init__(self, arquivo=ARQUIVO_PADRAO):
        self.arquivo = arquivo
        self.registros = []
        self.proximo_id = 1
        self.carregar()

    def carregar(self):
        if not os.path.exists(self.arquivo):
            return
        with open(self.arquivo, "r", encoding="utf-8") as f:
            conteudo = f.read().strip()
        if not conteudo:
            return
        dados = json.loads(conteudo)
        if isinstance(dados, list):
            dados = {"registros": dados}
        self.registros = dados.get("registros", [])
        self.proximo_id = dados.get(
            "proximo_id", max((r["id"] for r in self.registros), default=0) + 1
        )

    def salvar(self):
        dados = {"proximo_id": self.proximo_id, "registros": self.registros}
        temporario = self.arquivo + ".tmp"
        with open(temporario, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        os.replace(temporario, self.arquivo)

    @staticmethod
    def validar(dados, parcial=False):
        validados = {}
        for campo, tipo in CAMPOS.items():
            if campo not in dados:
                if parcial:
                    continue
                raise ValueError(f"Campo obrigatório ausente: {campo}")
            valor = dados[campo]
            if tipo is str:
                valor = str(valor).strip()
                if not valor:
                    raise ValueError(f"O campo '{campo}' não pode ser vazio.")
            else:
                try:
                    valor = int(valor)
                except (TypeError, ValueError):
                    raise ValueError(f"O campo '{campo}' deve ser um número inteiro.")
                if valor < 0:
                    raise ValueError(f"O campo '{campo}' não pode ser negativo.")
            validados[campo] = valor
        return validados

    def buscar_por_id(self, id_registro):
        for registro in self.registros:
            if registro["id"] == id_registro:
                return registro
        return None

    def incluir(self, dados):
        registro = {"id": self.proximo_id, **self.validar(dados)}
        self.registros.append(registro)
        self.proximo_id += 1
        self.salvar()
        return registro

    def alterar(self, id_registro, dados):
        registro = self.buscar_por_id(id_registro)
        if registro is None:
            raise KeyError(f"Registro {id_registro} não encontrado.")
        registro.update(self.validar(dados, parcial=True))
        self.salvar()
        return registro

    def excluir(self, id_registro):
        registro = self.buscar_por_id(id_registro)
        if registro is None:
            raise KeyError(f"Registro {id_registro} não encontrado.")
        self.registros.remove(registro)
        self.salvar()
        return registro

    def pesquisar(self, termo, campo=None):
        if campo is not None and campo not in CAMPOS_TEXTO:
            raise ValueError(f"Campo de texto inválido: {campo}")
        campos = [campo] if campo else CAMPOS_TEXTO
        termo_n = normalizar(termo)
        return [
            r for r in self.registros
            if any(termo_n in normalizar(r[c]) for c in campos)
        ]

    def listar_ordenado(self, campo, decrescente=False):
        if campo not in CAMPOS and campo != "id":
            raise ValueError(f"Campo inválido: {campo}")

        def chave(r):
            valor = r[campo]
            return normalizar(valor) if isinstance(valor, str) else valor

        return sorted(self.registros, key=chave, reverse=decrescente)


def formatar_tabela(registros, titulo=None):
    linhas = []
    if titulo:
        linhas += ["", f"=== {titulo} ==="]
    if not registros:
        linhas.append("(nenhum registro)")
        return "\n".join(linhas)
    cabecalho = ["id"] + list(CAMPOS)
    larguras = {
        c: max(len(c), *(len(str(r[c])) for r in registros)) for c in cabecalho
    }
    linha = " | ".join(c.upper().ljust(larguras[c]) for c in cabecalho)
    linhas += [linha, "-" * len(linha)]
    for r in registros:
        linhas.append(" | ".join(str(r[c]).ljust(larguras[c]) for c in cabecalho))
    linhas.append(f"Total: {len(registros)} registro(s)")
    return "\n".join(linhas)


def imprimir_tabela(registros, titulo=None):
    print(formatar_tabela(registros, titulo))


def powershell(comando):
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + comando],
        check=True, capture_output=True, text=True, encoding="utf-8")


def aspas_ps(texto):
    return "'" + texto.replace("'", "''") + "'"


def listar_impressoras():
    if platform.system() != "Windows":
        return []
    try:
        saida = powershell(
            "Get-CimInstance Win32_Printer | "
            "ForEach-Object { $_.Name + '|' + $_.Default }").stdout
    except (OSError, subprocess.CalledProcessError):
        return []
    impressoras = []
    for linha in saida.splitlines():
        if "|" in linha:
            nome, padrao = linha.rsplit("|", 1)
            impressoras.append((nome.strip(), padrao.strip().lower() == "true"))
    return impressoras


def escolher_impressora():
    impressoras = listar_impressoras()
    if not impressoras:
        return None
    print("\nImpressoras instaladas:")
    for i, (nome, padrao) in enumerate(impressoras, 1):
        print(f"{i} - {nome}" + ("  (padrão)" if padrao else ""))
    print("Obs.: 'Microsoft Print to PDF', 'XPS', 'OneNote' e 'Fax' não imprimem no papel.")
    escolha = input("Número da impressora [Enter = padrão]: ").strip()
    if escolha.isdigit() and 1 <= int(escolha) <= len(impressoras):
        return impressoras[int(escolha) - 1][0]
    return None


def imprimir_no_windows(caminho, impressora=None):
    destino = f" -Name {aspas_ps(impressora)}" if impressora else ""
    tentativas = [
        ("PowerShell", lambda: powershell(
            f"Get-Content -LiteralPath {aspas_ps(caminho)} -Encoding UTF8 | Out-Printer{destino}")),
    ]
    if impressora:
        tentativas.append(("Bloco de Notas", lambda: subprocess.run(
            ["notepad.exe", "/pt", caminho, impressora], check=True)))
    else:
        tentativas.append(("Bloco de Notas", lambda: subprocess.run(
            ["notepad.exe", "/p", caminho], check=True)))
        tentativas.append(("Windows", lambda: os.startfile(caminho, "print")))
    erros = []
    for nome, tentar in tentativas:
        try:
            tentar()
            return nome
        except subprocess.CalledProcessError as e:
            erros.append(f"{nome}: {(e.stderr or '').strip() or e}")
        except OSError as e:
            erros.append(f"{nome}: {e}")
    raise RuntimeError("; ".join(erros))


def enviar_para_impressora(caminho, impressora=None):
    if platform.system() == "Windows":
        return imprimir_no_windows(caminho, impressora)
    for comando in (["lp", caminho], ["lpr", caminho]):
        if shutil.which(comando[0]):
            subprocess.run(comando, check=True)
            return comando[0]
    raise RuntimeError("nenhum comando de impressão (lp/lpr) encontrado")


def ler_id(mensagem="Informe o ID: "):
    try:
        return int(input(mensagem))
    except ValueError:
        print("ID inválido.")
        return None


def menu_incluir(cad):
    dados = {campo: input(f"{campo.capitalize()}: ") for campo in CAMPOS}
    try:
        registro = cad.incluir(dados)
        print(f"Registro incluído com ID {registro['id']}.")
    except ValueError as e:
        print(f"Erro: {e}")


def menu_alterar(cad):
    id_registro = ler_id()
    if id_registro is None:
        return
    registro = cad.buscar_por_id(id_registro)
    if registro is None:
        print("Registro não encontrado.")
        return
    print("Deixe em branco para manter o valor atual.")
    dados = {}
    for campo in CAMPOS:
        valor = input(f"{campo.capitalize()} [{registro[campo]}]: ").strip()
        if valor:
            dados[campo] = valor
    try:
        cad.alterar(id_registro, dados)
        print("Registro alterado.")
    except ValueError as e:
        print(f"Erro: {e}")


def menu_excluir(cad):
    id_registro = ler_id()
    if id_registro is None:
        return
    registro = cad.buscar_por_id(id_registro)
    if registro is None:
        print("Registro não encontrado.")
        return
    imprimir_tabela([registro])
    if input("Confirma a exclusão? (s/n): ").strip().lower() == "s":
        cad.excluir(id_registro)
        print("Registro excluído.")
    else:
        print("Exclusão cancelada.")


def menu_pesquisar(cad):
    opcoes = ["todos"] + CAMPOS_TEXTO
    print("Campos: " + ", ".join(f"{i} - {c}" for i, c in enumerate(opcoes)))
    escolha = input("Pesquisar em qual campo? [0]: ").strip() or "0"
    if not escolha.isdigit() or int(escolha) >= len(opcoes):
        print("Opção inválida.")
        return
    campo = None if escolha == "0" else opcoes[int(escolha)]
    termo = input("Termo de pesquisa: ")
    imprimir_tabela(cad.pesquisar(termo, campo), f"Resultado da pesquisa '{termo}'")


def menu_listar(cad):
    imprimir_tabela(cad.listar_ordenado("nome"), "Lista ordenada por NOME")
    imprimir_tabela(cad.listar_ordenado("idade"), "Lista ordenada por IDADE")


def menu_imprimir(cad, arquivo_saida=ARQUIVO_IMPRESSAO):
    texto = "\n".join([
        "RELATÓRIO DE CLIENTES",
        formatar_tabela(cad.listar_ordenado("nome"), "Lista ordenada por NOME"),
        formatar_tabela(cad.listar_ordenado("idade"), "Lista ordenada por IDADE"),
    ])
    caminho = os.path.abspath(arquivo_saida)
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(texto + "\n")
    print(f"Relatório salvo em: {caminho}")
    impressora = escolher_impressora()
    try:
        metodo = enviar_para_impressora(caminho, impressora)
        print(f"Relatório enviado para '{impressora or 'impressora padrão'}' (via {metodo}).")
    except Exception as e:
        print(f"Não foi possível enviar para a impressora ({e}).")
        print("Abra o arquivo acima e imprima pelo editor de texto (Ctrl+P).")


def main(arquivo=ARQUIVO_PADRAO):
    cad = Cadastro(arquivo)
    acoes = {
        "1": ("Incluir", menu_incluir),
        "2": ("Alterar", menu_alterar),
        "3": ("Excluir", menu_excluir),
        "4": ("Pesquisar (campos texto)", menu_pesquisar),
        "5": ("Listar ordenado por nome e por idade", menu_listar),
        "6": ("Imprimir listas na impressora", menu_imprimir),
    }
    while True:
        print("\n===== CADASTRO DE CLIENTES =====")
        for chave, (descricao, _) in acoes.items():
            print(f"{chave} - {descricao}")
        print("0 - Sair")
        opcao = input("Opção: ").strip()
        if opcao == "0":
            print("Até logo!")
            break
        if opcao in acoes:
            acoes[opcao][1](cad)
        else:
            print("Opção inválida.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nEncerrado.")
