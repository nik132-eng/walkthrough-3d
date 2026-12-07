-- CreateEnum
CREATE TYPE "JobStatus" AS ENUM ('QUEUED', 'BUILDING', 'LIGHTING', 'PACKING', 'REVIEW', 'READY', 'FAILED');

-- AlterTable
ALTER TABLE "House" ADD COLUMN     "exteriorImageKey" TEXT,
ADD COLUMN     "intake" JSONB,
ADD COLUMN     "ownerId" TEXT;

-- AlterTable
ALTER TABLE "User" ADD COLUMN     "email" TEXT;

-- CreateTable
CREATE TABLE "BuildJob" (
    "id" TEXT NOT NULL,
    "houseId" TEXT NOT NULL,
    "version" INTEGER NOT NULL,
    "status" "JobStatus" NOT NULL DEFAULT 'QUEUED',
    "message" TEXT,
    "attempts" INTEGER NOT NULL DEFAULT 0,
    "claimedAt" TIMESTAMP(3),
    "createdById" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "BuildJob_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE INDEX "BuildJob_status_createdAt_idx" ON "BuildJob"("status", "createdAt");

-- CreateIndex
CREATE INDEX "BuildJob_houseId_idx" ON "BuildJob"("houseId");

-- CreateIndex
CREATE INDEX "House_ownerId_idx" ON "House"("ownerId");

-- AddForeignKey
ALTER TABLE "House" ADD CONSTRAINT "House_ownerId_fkey" FOREIGN KEY ("ownerId") REFERENCES "User"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "BuildJob" ADD CONSTRAINT "BuildJob_houseId_fkey" FOREIGN KEY ("houseId") REFERENCES "House"("id") ON DELETE CASCADE ON UPDATE CASCADE;
