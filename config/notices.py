from django.contrib import messages
from django.contrib.messages.storage.base import Message
from django.http import HttpRequest


def pop_notice(request: HttpRequest, tag: str) -> Message | None:
    """取出這個頁面的提示，其他頁面的提示放回去，留給它們自己的頁面顯示。

    同一頁有多則提示時只回傳最後一則，例如回應遺失後重送，佇列裡會留下前一次的提示。
    """
    notice = None
    for message in messages.get_messages(request):
        if message.extra_tags == tag:
            notice = message
        else:
            messages.add_message(
                request, message.level, message.message, extra_tags=message.extra_tags
            )
    return notice
