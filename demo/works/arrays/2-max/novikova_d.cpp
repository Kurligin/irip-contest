#include <bits/stdc++.h>
using namespace std;

int main() {
    int n;
    cin >> n;
    vector<long long> a(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    int p = 0;
    for (int i = 1; i < n; i++)
        if (a[i] > a[p]) p = i;
    cout << a[p] << " " << p + 1 << endl;
}
