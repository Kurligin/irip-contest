#include <bits/stdc++.h>
using namespace std;

int n;
vector<int> a;

int lb(int x) {  // первый >= x
    int l = 0, r = n;
    while (l < r) {
        int m = (l + r) / 2;
        if (a[m] < x) l = m + 1;
        else r = m;
    }
    return l;
}

int ub(int x) {  // первый > x
    int l = 0, r = n;
    while (l < r) {
        int m = (l + r) / 2;
        if (a[m] <= x) l = m + 1;
        else r = m;
    }
    return l;
}

int main() {
    ios::sync_with_stdio(0);
    cin.tie(0);
    cin >> n;
    a.resize(n);
    for (auto &x : a) cin >> x;
    int q;
    cin >> q;
    while (q--) {
        int x;
        cin >> x;
        cout << ub(x) - lb(x) << " ";
    }
    cout << endl;
}
