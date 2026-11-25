import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from memory_harness.catalog.application.catalog_draft import propose_catalog
from memory_harness.catalog.infrastructure.catalog_check import check_with_store
from memory_harness.shared.paths import REPOSITORY_ROOT

SCRIPT = REPOSITORY_ROOT / "benchmarks" / "build_catalog.py"
FILES = {
    "src/app/api/invoices/[id]/route.ts": "export async function GET() {}",
    "src/app/api/purchase-orders/route.ts": "export async function POST() {}",
    "src/features/billing/invoices/invoiceService.ts": "export const x = 1",
    "src/features/billing/invoices/InvoiceTable.tsx": "export const x = 1",
    "src/features/billing/payments/paymentService.ts": "export const x = 1",
    "src/features/billing/payments/PaymentList.tsx": "export const x = 1",
    "src/features/billing/billingApi.ts": "export const x = 1",
    "src/features/purchase-orders/PurchaseOrderForm.tsx": "export const x = 1",
    "src/components/Button.tsx": "export const x = 1",
    "prisma/schema.prisma": "model Invoice {\n id Int @id\n}\nmodel PurchaseOrder {\n id Int @id\n}\nmodel Payment {\n id Int\n}\n",
    "docs/README.md": "# Billing\n\nThe billing area issues invoices and records payments for customers.\n",
    ".gitignore": "copied/\n",
    # Ignored files must not create domains.
    "copied/ledger/ledgerService.ts": "export const x = 1",
    "copied/ledger/LedgerTable.tsx": "export const x = 1",
}
# One small shop written in eight languages. No language has its own rule in the builder.
POLYGLOT = {
    "internal/billing/invoice.go": 'package billing\n\ntype Invoice struct { ID int }\n\nfunc routes(r *gin.Engine) { r.GET("/invoices/:id", get) }\n',
    "internal/billing/payment.go": "package billing\n\ntype Payment struct {}\n",
    "shipping/src/shipment.rs": "pub mod shipping;\npub struct Shipment { id: u64 }\n",
    "Api/Controllers/OrdersController.cs": 'namespace Shop.Api.Controllers;\n[Route("/orders")]\npublic record Order(int Id);\n',
    "lib/shop/inventory/stock_item.ex": 'defmodule Shop.Inventory.StockItem do\n  schema "stock_items" do\n  end\nend\n',
    "src/main/java/com/acme/shop/loyalty/LoyaltyPoints.java": 'package com.acme.shop.loyalty;\n@Table(name = "loyalty_points")\npublic class LoyaltyPoints {}\n',
    "app/models/refund.rb": 'class Refund < ApplicationRecord\n  self.table_name = "refunds"\nend\n',
    "app/Http/Controllers/RefundController.php": '<?php\nRoute::post("/refunds", [RefundController::class]);\n',
    "db/schema.sql": "CREATE TABLE invoices (id int);\nCREATE TABLE orders (id int);\n",
    "src/main/java/com/acme/shop/util/StringUtils.java": "package com.acme.shop.util;\npublic class StringUtils {}\n",
    "README.md": "# Shop\n\n## Inventory\n\nInventory tracks every stock item in each warehouse.\n",
}
POLYGLOT_COMMITS = [
    "feat(loyalty): points",
    "fix(shipping): carrier",
    "feat(inventory): reorder",
]
COMMITS = [
    "feat(billing): add invoice export",
    "fix(invoices): rounding",
    "feat(purchase-orders): approval step",
    "fix payment retries",
]


def make_repo(root: Path, files: dict, commits: list[str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def git(*args):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    git("add", "-A")
    git("commit", "-qm", commits[0])
    for subject in commits[1:]:
        git("commit", "-q", "--allow-empty", "-m", subject)
    return root


class BuildCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.repo = make_repo(Path(cls.folder.name) / "shop", FILES, COMMITS)
        cls.result = propose_catalog(cls.repo)
        cls.domains = {d["id"]: d for d in cls.result["catalog"]["domains"]}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_domains_come_from_several_kinds_of_evidence(self):
        self.assertTrue(
            {"billing", "invoice", "payment", "purchase_order"} <= set(self.domains)
        )
        self.assertNotIn("button", self.domains, "One kind of evidence is not enough.")
        self.assertNotIn("ledger", self.domains, "Files that git ignores are not read.")
        self.assertEqual(self.domains["payment"]["parent"], "billing")

    def test_aliases_match_the_way_the_labeler_splits_words(self):
        aliases = self.domains["purchase_order"]["aliases"]
        # CamelCase stays one word in a prompt, so the joined form must be an alias too.
        for form in ("purchase orders", "purchaseorder", "purchaseorders"):
            self.assertIn(form, aliases)
        self.assertEqual(
            self.domains["billing"]["aliases"], [], "Billing has no plural."
        )
        self.assertIn("issues invoices", self.domains["billing"]["description"])

    def test_catalog_loads_and_modules_point_at_domains(self):
        self.assertIn("accepts", check_with_store(self.result["catalog"]))
        modules = self.result["modules"]
        self.assertEqual(modules["src/features/billing/payments/"], "payment")
        self.assertTrue(set(modules.values()) <= set(self.domains))

    def test_cli_writes_outside_the_repository_only_and_leaves_it_unchanged(self):
        inside = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                str(self.repo),
                "--out",
                str(self.repo / "catalog"),
            ],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(inside.returncode, 0)
        out = Path(self.folder.name) / "out"
        subprocess.run(
            [sys.executable, str(SCRIPT), str(self.repo), "--out", str(out)],
            check=True,
            capture_output=True,
        )
        self.assertEqual(
            {p.name for p in out.iterdir()},
            {"domains.json", "modules.json", "evidence.md"},
        )
        self.assertEqual(json.loads((out / "domains.json").read_text())["version"], 1)
        status = subprocess.run(
            ["git", "-C", str(self.repo), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        self.assertEqual(status, "")


class PolyglotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        repo = make_repo(Path(cls.folder.name) / "poly", POLYGLOT, POLYGLOT_COMMITS)
        cls.result = propose_catalog(repo)
        cls.domains = {d["id"]: d for d in cls.result["catalog"]["domains"]}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_every_language_contributes_domains(self):
        expected = {
            "invoice": "billing",  # Go struct, Go route string, SQL table
            "payment": "billing",  # Go struct in the billing package
            "billing": None,  # A Go package that groups two domains
            "shipment": "shipping",  # Rust struct
            "order": None,  # C# record, route attribute, SQL table
            "stock": "inventory",  # Elixir module and schema
            "loyalty_point": "loyalty",  # Java class and table annotation
            "refund": None,  # Ruby model, PHP route
        }
        for domain, parent in expected.items():
            self.assertIn(domain, self.domains)
            self.assertEqual(self.domains[domain].get("parent"), parent, domain)

    def test_organisation_project_and_utility_names_are_not_domains(self):
        for name in ("acme", "shop", "util", "string", "controller", "api"):
            self.assertNotIn(name, self.domains)
        reasons = {"_".join(r["key"]): r["reason"] for r in self.result["dropped"]}
        self.assertEqual(
            reasons.get("shop"), "a project root folder or the repository name"
        )
        self.assertIn("accepts", check_with_store(self.result["catalog"]))


if __name__ == "__main__":
    unittest.main()
