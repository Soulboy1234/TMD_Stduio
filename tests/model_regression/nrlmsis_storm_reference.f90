program storm_reference
  use msis_constants, only: rp
  use msis_init, only: msisinit
  use msis_calc, only: msiscalc
  implicit none
  real(4) :: switches(25)
  real(rp) :: doy, utc_seconds, alt, lat, lon, flux, flux_81d, ap(7), rho(10), temperature
  integer :: status
  switches = 1.0
  switches(9) = -1.0
  call msisinit(parmpath='', parmfile='msis21.parm', switch_legacy=switches)
  do
    read(*, *, iostat=status) doy, utc_seconds, alt, lat, lon, flux, flux_81d, ap
    if (status /= 0) exit
    call msiscalc(doy, utc_seconds, alt, lat, lon, flux_81d, flux, ap, temperature, rho)
    write(*,'(3ES26.16)') rho(1), temperature, rho(5)
  end do
end program storm_reference
