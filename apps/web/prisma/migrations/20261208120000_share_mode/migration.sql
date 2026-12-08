-- Share mode per house (Open link / Private link). Additive only: every existing house becomes PRIVATE (the default),
-- which is exactly today's behaviour; no existing column or value changes.

-- CreateEnum
CREATE TYPE "ShareMode" AS ENUM ('PRIVATE', 'OPEN');

-- AlterTable
ALTER TABLE "House" ADD COLUMN     "shareMode" "ShareMode" NOT NULL DEFAULT 'PRIVATE';
