# runs all my test cases with issue width 1 to 4 (1 CDB) and saves the output in results/
# then runs check_tests.py, which checks every run against a simple reference interpreter
cd code
for t in ../tests/*.in
do
  for w in 1 2 3 4
  do
    name=$(basename $t .in)
    python3 main.py $t $w > ../results/${name}_width$w.txt
    echo "$name width $w: $(grep 'Total cycles' ../results/${name}_width$w.txt)"
  done
done
cd ..
python3 check_tests.py > results/check_summary.txt
tail -1 results/check_summary.txt
