-- The image an auto-trace draft was drawn on (a straightened photo, a PDF page, a drawn DXF). Additive only: one nullable
-- column; existing traces keep NULL and the editor keeps showing their uploaded image.

-- AlterTable
ALTER TABLE "Trace" ADD COLUMN     "workImageKey" TEXT;
