#include <iostream>
#include <vector>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<long long> a(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    long long s = 0;
    for (int i = 0; i < n; i++) {  // the prefix sum again from scratch: O(n^2)
        s = 0;
        for (int j = 0; j <= i; j++) s += a[j];
    }
    cout << s << "\n";
    return 0;
}
