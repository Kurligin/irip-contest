#include <iostream>
using namespace std;

int main() {
    int q;
    cin >> q;
    while (q--) {
        long long n;
        cin >> n;
        long long l = 0, r = 2000000000;
        while (l < r) {
            long long m = (l + r + 1) / 2;
            if (m <= n / m) l = m;
            else r = m - 1;
        }
        cout << l << "\n";
    }
    return 0;
}
