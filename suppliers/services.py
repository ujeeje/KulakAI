from decimal import Decimal
from .models import Supplier

DEFAULT_NETWORK_SUPPLIERS = [
    {
        "supplier_name": "CV Ayam Jaya Cikarang",
        "contact_name": "H. Hendra",
        "whatsapp_number": "628128100201",
        "area": "RPH Cikarang Utara",
        "commodities": "Ayam Broiler, Daging Ayam Fillet",
        "reputation_score": Decimal("97.5"),
    },
    {
        "supplier_name": "UD Ternak Makmur Bekasi",
        "contact_name": "Pak Slamet",
        "whatsapp_number": "628128100202",
        "area": "Pasar Induk Cibitung",
        "commodities": "Ayam Broiler, Telur Ayam",
        "reputation_score": Decimal("95.0"),
    },
    {
        "supplier_name": "Mitra Unggas Nusantara",
        "contact_name": "Bu Rina",
        "whatsapp_number": "628128100203",
        "area": "Tambun Selatan",
        "commodities": "Ayam Broiler, Telur Ayam, Daging Sapi",
        "reputation_score": Decimal("92.5"),
    },
    {
        "supplier_name": "PB Beras Sumber Pangan",
        "contact_name": "Pak Wahyu",
        "whatsapp_number": "628128100204",
        "area": "Karawang Barat",
        "commodities": "Beras Medium, Beras Premium, Minyak Goreng",
        "reputation_score": Decimal("98.0"),
    },
    {
        "supplier_name": "Grosir Sembako Cibitung",
        "contact_name": "Ko Arief",
        "whatsapp_number": "628128100205",
        "area": "Pasar Induk Cibitung",
        "commodities": "Beras Medium, Minyak Goreng, Tepung Terigu, Gula Pasir",
        "reputation_score": Decimal("94.5"),
    },
    {
        "supplier_name": "Tani Segar Cipanas",
        "contact_name": "Kang Dedi",
        "whatsapp_number": "628128100206",
        "area": "Pasar Induk Cibitung",
        "commodities": "Wortel, Kol Putih, Buncis, Sawi Hijau, Bayam",
        "reputation_score": Decimal("96.5"),
    },
    {
        "supplier_name": "Lapak Sayur Barokah",
        "contact_name": "Bu Yati",
        "whatsapp_number": "628128100207",
        "area": "Pasar Cikarang",
        "commodities": "Wortel, Kol Putih, Buncis, Kentang, Tomat",
        "reputation_score": Decimal("93.5"),
    },
    {
        "supplier_name": "UD Rempah & Cabai Jaya",
        "contact_name": "Bang Anton",
        "whatsapp_number": "628128100208",
        "area": "Pasar Induk Kramat Jati",
        "commodities": "Cabai Merah, Cabai Rawit, Bawang Merah, Bawang Putih",
        "reputation_score": Decimal("95.5"),
    },
    {
        "supplier_name": "Sentra Tahu Tempe Prima",
        "contact_name": "Pak Sutrisno",
        "whatsapp_number": "628128100209",
        "area": "Cikarang Selatan",
        "commodities": "Tahu Putih, Tempe Papan",
        "reputation_score": Decimal("96.0"),
    },
    {
        "supplier_name": "Mina Segar Muara",
        "contact_name": "Pak Bahri",
        "whatsapp_number": "628128100210",
        "area": "Bekasi Timur",
        "commodities": "Ikan Nila, Ikan Lele, Ikan Kembung",
        "reputation_score": Decimal("94.0"),
    },
]


def provision_verified_suppliers_for_kitchen(kitchen):
    """Menyiapkan salinan direktori pemasok terverifikasi jaringan KulakAI untuk akun dapur baru."""
    if Supplier.objects.filter(kitchen=kitchen).exists():
        return
    Supplier.objects.bulk_create(
        [
            Supplier(
                kitchen=kitchen,
                supplier_name=item["supplier_name"],
                contact_name=item["contact_name"],
                whatsapp_number=item["whatsapp_number"],
                area=item["area"],
                commodities=item["commodities"],
                status=Supplier.Status.REGULAR,
                reputation_score=item["reputation_score"],
                is_verified=True,
                is_active=True,
            )
            for item in DEFAULT_NETWORK_SUPPLIERS
        ]
    )


def get_commodity_suggestions(kitchen):
    """Mengumpulkan daftar nama komoditas unik dari jaringan pemasok dapur untuk autocomplete."""
    provision_verified_suppliers_for_kitchen(kitchen)
    seen = {}
    for sup in Supplier.objects.filter(kitchen=kitchen, is_active=True):
        for comm in sup.commodity_list:
            key = comm.lower()
            if key not in seen:
                seen[key] = comm
    return sorted(seen.values())
