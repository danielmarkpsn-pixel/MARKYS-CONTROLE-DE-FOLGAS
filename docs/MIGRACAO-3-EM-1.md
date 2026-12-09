# MARKYS: Vercel + Neon + Cloudflare R2

Fase 1: entrada ASGI e configuração PostgreSQL. Ainda não publicar em produção.

## Ambiente de teste
- Criar projeto Vercel separado, apontando para migracao-3-em-1.
- Criar banco Neon separado e restaurar backup PostgreSQL em ambiente de teste.
- Configurar DATABASE_URL (TLS obrigatório), APP_ENV=production, COOKIE_HTTPS_ONLY=true, APP_SECRET_KEY, ADMIN_USERNAME, ADMIN_PASSWORD e MARKYS_UNIT_NAME no painel, nunca no Git.
- Verificar inicialização, migrações, autenticação e isolamento das unidades.

## Fase 2 (pendente)
R2 privado, upload/download autenticado com URLs assinadas de curta duração para evitar limite de corpo de funções Vercel. Preservar metadados e conteúdo legado até verificar hashes e contagens. Não remover BYTEA antes de validar a migração. Revisar autorização por unidade.

## Corte final
Backup completo, janela sem escrita, restauração final, validação de contagens e arquivos, testes de todos os módulos e aprovação antes de desativar Render. Verificar plano Vercel adequado ao uso institucional.
