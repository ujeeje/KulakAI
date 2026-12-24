from django.shortcuts import render


def index(request):
    return render(request, "pengadaan/index.html", {"page_title": "Pengadaan"})
