-- Share mode "link with username and password" (CREDENTIALS). Additive only: a new enum value and two nullable columns;
-- every existing house keeps its mode (default PRIVATE), nothing is rewritten.

-- AlterEnum
ALTER TYPE "ShareMode" ADD VALUE 'CREDENTIALS';

-- AlterTable
ALTER TABLE "House" ADD COLUMN     "shareUsername" TEXT,
ADD COLUMN     "sharePasswordHash" TEXT;
