from django.shortcuts import render


def index(request):
    return render(request, "procurement/index.html", {"page_title": "Pengadaan"})
