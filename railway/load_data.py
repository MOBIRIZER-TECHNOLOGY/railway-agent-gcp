"""Put the dummy data into Firestore. Running it again writes the same records and adds none.

  GOOGLE_CLOUD_PROJECT=your-project python -m railway.load_data
"""
from google.cloud import firestore

from . import dummy


def load(client: firestore.Client) -> dict[str, int]:
    writer = client.bulk_writer()
    for kind, records in dummy.build().items():
        for key, record in records.items():
            writer.set(client.collection(kind).document(key), record)
    writer.close()
    return {kind: client.collection(kind).count().get()[0][0].value for kind in dummy.build()}


if __name__ == "__main__":
    for kind, number in load(firestore.Client()).items():
        print(f"{kind}: {number} records")
