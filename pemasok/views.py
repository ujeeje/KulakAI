from django.shortcuts import render


def index(request):
    return render(request, "pemasok/index.html", {"page_title": "Daftar Pemasok"})
