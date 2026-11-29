import os
import io

class StorageEngine:
    def __init__(self, base_folder="uploads"):
        self.base_folder = os.path.abspath(base_folder)
        os.makedirs(self.base_folder, exist_ok=True)
        self.s3_client = None
        self.bucket = os.getenv("S3_BUCKET_NAME")
        app_env = os.getenv("APP_ENV", os.getenv("FLASK_ENV", "development")).lower()
        allow_s3 = app_env == "production" or os.getenv("ALLOW_S3_IN_DEV", "").lower() == "true"

        if allow_s3 and (os.getenv("STORAGE_BACKEND", "").lower() == "s3" or os.getenv("AWS_ACCESS_KEY_ID")):
            try:
                import boto3
                self.s3_client = boto3.client(
                    "s3",
                    endpoint_url=os.getenv("S3_ENDPOINT_URL"),
                    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
                    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
                    region_name=os.getenv("AWS_REGION", "us-east-1")
                )
            except Exception as e:
                print(f"[StorageEngine] S3 init warning (falling back to local): {e}")

    def put_raw(self, photo_id, raw_bytes: bytes, filename_prefix="capture", ext="jpg") -> str:
        """Stores untouched original bytes. Returns storage_key string."""
        key = f"photos/{photo_id}_{filename_prefix}.{ext.lstrip('.')}"
        
        if self.s3_client and self.bucket:
            self.s3_client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=raw_bytes,
                ContentType=f"image/{ext.lower()}"
            )
            return key

        # Local storage fallback
        local_path = os.path.join(self.base_folder, key.replace('/', os.sep))
        os.makedirs(os.path.dirname(local_path), exist_ok=True)
        with open(local_path, "wb") as f:
            f.write(raw_bytes)
        return key

    def get_raw(self, storage_key: str) -> bytes:
        """Retrieves exact bytes for a storage_key or file_path."""
        if not storage_key:
            return b""
            
        if self.s3_client and self.bucket and not os.path.exists(storage_key):
            try:
                resp = self.s3_client.get_object(Bucket=self.bucket, Key=storage_key)
                return resp["Body"].read()
            except Exception:
                pass

        # Try relative to base_folder
        candidates = [
            storage_key,
            os.path.join(self.base_folder, storage_key),
            os.path.join(self.base_folder, storage_key.replace('/', os.sep))
        ]
        
        for p in candidates:
            if os.path.exists(p) and os.path.isfile(p):
                with open(p, "rb") as f:
                    return f.read()

        raise FileNotFoundError(f"Storage key or path not found: {storage_key}")

    def exists(self, storage_key: str) -> bool:
        try:
            return len(self.get_raw(storage_key)) > 0
        except Exception:
            return False

storage = StorageEngine()

