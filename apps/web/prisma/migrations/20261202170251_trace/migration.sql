-- CreateTable
CREATE TABLE "Trace" (
    "houseId" TEXT NOT NULL,
    "version" INTEGER NOT NULL,
    "data" JSONB NOT NULL,
    "lines" JSONB,
    "imageKey" TEXT,
    "updatedById" TEXT,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Trace_pkey" PRIMARY KEY ("houseId","version")
);

-- AddForeignKey
ALTER TABLE "Trace" ADD CONSTRAINT "Trace_houseId_fkey" FOREIGN KEY ("houseId") REFERENCES "House"("id") ON DELETE CASCADE ON UPDATE CASCADE;
