from apps.store.models import StoreSettings

PLACEHOLDER_NUMBER = "5500000000000"


def missing_to_open(store: StoreSettings) -> list[str]:
    requirements = {
        "o número do WhatsApp": store.whatsapp_number != PLACEHOLDER_NUMBER,
        "o nome do vendedor": bool(store.seller_name),
        "o CPF ou CNPJ": bool(store.seller_document),
        "o endereço de contato": bool(store.seller_address),
    }
    return [name for name, is_filled in requirements.items() if not is_filled]
