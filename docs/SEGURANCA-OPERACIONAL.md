# Segurança operacional

## Ativação do segundo fator
Antes de ativar, mantenha acesso administrativo ao painel Render e confirme a homologação.
Gere localmente uma chave aleatória com:
```sh
python -c "import secrets,base64; print(base64.b32encode(secrets.token_bytes(20)).decode())"
```
Não publique a chave em commits, mensagens ou logs. No autenticador, adicione uma conta por chave manual, tipo baseado em tempo, seis dígitos, período de 30 segundos, SHA-1. Guarde uma cópia em cofre de senhas independente do telefone.
Configure ADMIN_TOTP_SECRET no ambiente privado do serviço Render e publique a versão homologada. Teste em janela privada. Usuários comuns não precisam de código.

## Recuperação administrativa
Se perder o telefone, restaure a chave pelo cofre. Se não for possível, o responsável autorizado pelo Render deve remover temporariamente ADMIN_TOTP_SECRET, publicar novamente, gerar outra chave e reativar imediatamente. Revogue sessões desconhecidas na Central de Segurança e revise a auditoria. Não existe código de recuperação descartável nesta versão. Proteja a conta Render com MFA. A troca de chave não encerra automaticamente sessões já emitidas.

## Backup
Confirme o plano PostgreSQL e a retenção de backups no painel Render. Não presuma que o plano gratuito oferece recuperação automática.
Antes de cada deploy com migração, faça um backup lógico com pg_dump compatível com a versão do servidor, usando credenciais privadas e TLS. Armazene o arquivo criptografado fora do serviço, com acesso restrito e retenção definida pela instituição. Nunca coloque backups no GitHub.
Teste a restauração com pg_restore em um banco separado, nunca sobre produção. Confira usuários, unidades, funcionários, folgas, férias e licenças. Registre data, resultado e responsável.
Recomenda-se backup diário, retenção inicial de 30 dias sujeita à política institucional e teste mensal de restauração. A automação depende de um destino privado e de credenciais autorizadas; este documento não ativa backups.
