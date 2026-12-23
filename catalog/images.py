import logging
from contextlib import contextmanager

from django.db import transaction

logger = logging.getLogger(__name__)


def store_image(field, upload, files):
    # 先記下預定路徑，儲存後再更新為實際路徑；寫到一半失敗也能嘗試清除。
    storage = field.storage
    name = field.field.generate_filename(field.instance, upload.name)
    name = storage.get_available_name(name, max_length=field.field.max_length)
    files.append((storage, name))
    stored = storage.save(name, upload, max_length=field.field.max_length)
    files[-1] = (storage, stored)
    setattr(field.instance, field.field.attname, stored)


def delete_images(files):
    for storage, name in files:
        try:
            storage.delete(name)
        except Exception:
            logger.exception("無法清除圖片 %s", name)


@contextmanager
def image_transaction():
    files = []
    try:
        with transaction.atomic():
            yield files
    except BaseException:
        # 包含處理請求逾時被中止的情形，資料庫回滾時也要清掉本次寫入的圖片。
        delete_images(files)
        raise
