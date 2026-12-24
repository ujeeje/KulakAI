from django.shortcuts import render


def index(request):
    return render(request, "keuangan/index.html", {"page_title": "Keuangan"})
