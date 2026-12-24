from django.shortcuts import render


def index(request):
    return render(request, "suppliers/index.html", {"page_title": "Daftar Pemasok"})
